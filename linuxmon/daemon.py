from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .alerter import Alerter
from .collector import MetricsCollector
from .config import Config, load_config
from .storage import MetricsStorage

logger = logging.getLogger("linuxmon")

_CLEANUP_EVERY_N_CYCLES = 288


def _setup_logging(log_file: str) -> None:
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(log_file, maxBytes=10 * 1024 * 1024, backupCount=5)
    file_handler.setFormatter(fmt)
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(file_handler)
    root.addHandler(stream_handler)


def _sd_notify(state: str) -> None:
    sock_path = os.environ.get("NOTIFY_SOCKET")
    if not sock_path:
        return
    import socket

    addr = sock_path.lstrip("@") if sock_path.startswith("@") else sock_path
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.sendto(state.encode(), addr)
    except OSError:
        pass


def _write_pid(pid_file: str) -> None:
    Path(pid_file).parent.mkdir(parents=True, exist_ok=True)
    Path(pid_file).write_text(str(os.getpid()))


def _read_pid(pid_file: str) -> int | None:
    try:
        return int(Path(pid_file).read_text().strip())
    except (FileNotFoundError, ValueError):
        return None


def _remove_pid(pid_file: str) -> None:
    try:
        Path(pid_file).unlink()
    except FileNotFoundError:
        pass


def _is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


class DaemonRunner:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._running = False
        self._collector = MetricsCollector(top_n=config.top_processes)
        self._storage = MetricsStorage(config.db_file)
        self._alerter = Alerter(config)

    def run(self) -> None:
        signal.signal(signal.SIGTERM, self._handle_signal)
        signal.signal(signal.SIGINT, self._handle_signal)

        _write_pid(self._config.pid_file)
        self._running = True
        cleanup_counter = 0

        logger.info("linuxmon daemon started (pid=%d, interval=%ds)", os.getpid(), self._config.poll_interval)
        _sd_notify("READY=1\nSTATUS=Monitoring active")

        try:
            while self._running:
                try:
                    metrics = self._collector.collect()
                    self._storage.insert_metrics(metrics)
                    alerts = self._alerter.check_and_alert(metrics)

                    for alert in alerts:
                        logger.warning("ALERT: %s", alert)
                        self._storage.insert_alert("threshold", alert)

                    logger.info(
                        "cpu=%.1f%% mem=%.1f%% load=%.2f disks=%d alerts=%d",
                        metrics.cpu.percent,
                        metrics.memory.percent,
                        metrics.cpu.load_avg_1m,
                        len(metrics.disks),
                        len(alerts),
                    )

                    cleanup_counter += 1
                    if cleanup_counter >= _CLEANUP_EVERY_N_CYCLES:
                        self._storage.cleanup_old_data(self._config.retention_days)
                        cleanup_counter = 0

                except Exception:
                    logger.exception("Collection cycle failed")

                time.sleep(self._config.poll_interval)
        finally:
            _remove_pid(self._config.pid_file)
            _sd_notify("STOPPING=1")
            logger.info("linuxmon daemon stopped")

    def _handle_signal(self, signum: int, _frame: object) -> None:
        logger.info("Received signal %d, shutting down", signum)
        self._running = False


def cmd_start(config: Config) -> None:
    pid = _read_pid(config.pid_file)
    if pid and _is_running(pid):
        print(f"linuxmon is already running (pid={pid})", file=sys.stderr)
        sys.exit(1)
    _setup_logging(config.log_file)
    DaemonRunner(config).run()


def cmd_stop(config: Config) -> None:
    pid = _read_pid(config.pid_file)
    if not pid or not _is_running(pid):
        print("linuxmon is not running", file=sys.stderr)
        sys.exit(1)

    os.kill(pid, signal.SIGTERM)
    for _ in range(60):
        time.sleep(0.5)
        if not _is_running(pid):
            print("linuxmon stopped")
            return

    print("Daemon did not stop in time, sending SIGKILL", file=sys.stderr)
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def cmd_status(config: Config) -> None:
    pid = _read_pid(config.pid_file)
    if pid and _is_running(pid):
        print(f"linuxmon is running (pid={pid})")
    else:
        print("linuxmon is not running")
        sys.exit(1)


def cmd_report(config: Config) -> None:
    logging.disable(logging.CRITICAL)
    storage = MetricsStorage(config.db_file)
    collector = MetricsCollector(top_n=config.top_processes)

    print("\n=== linuxmon Live Report ===\n")
    m = collector.collect()

    print(f"  CPU     {m.cpu.percent:5.1f}%   load: {m.cpu.load_avg_1m:.2f} / {m.cpu.load_avg_5m:.2f} / {m.cpu.load_avg_15m:.2f}")
    if m.cpu.temp_celsius:
        print(f"  Temp    {m.cpu.temp_celsius:.1f} °C")
    if m.cpu.freq_mhz:
        print(f"  Freq    {m.cpu.freq_mhz:.0f} MHz")
    print(f"  Memory  {m.memory.percent:5.1f}%   {m.memory.used_gb:.1f} / {m.memory.total_gb:.1f} GB")
    print(f"  Swap    {m.swap.percent:5.1f}%   {m.swap.used_gb:.1f} / {m.swap.total_gb:.1f} GB")

    if m.disks:
        print("\n  Disks")
        for d in m.disks:
            bar = "#" * int(d.percent / 5) + "-" * (20 - int(d.percent / 5))
            print(f"    {d.path:<18} [{bar}] {d.percent:5.1f}%  {d.used_gb:.1f}/{d.total_gb:.1f} GB  R:{d.read_mb_s:.1f} W:{d.write_mb_s:.1f} MB/s")

    if m.networks:
        print("\n  Network")
        for n in m.networks:
            print(f"    {n.interface:<12}  rx {n.bytes_recv:>14,} B   tx {n.bytes_sent:>14,} B")

    if m.top_processes:
        print("\n  Top Processes (by CPU)")
        for p in m.top_processes[:8]:
            print(f"    {p.pid:>7}  {p.name:<20}  cpu={p.cpu_percent:5.1f}%  mem={p.mem_percent:5.1f}%  {p.status}")

    recent_alerts = storage.get_recent_alerts(hours=24)
    if recent_alerts:
        print(f"\n  Alerts (last 24 h): {len(recent_alerts)}")
        for a in recent_alerts[:5]:
            print(f"    [{a['timestamp']}]  {a['message']}")

    print()


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="linuxmon",
        description="Linux system monitoring daemon",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Examples:\n"
               "  linuxmon start               # start the daemon\n"
               "  linuxmon status              # check daemon status\n"
               "  linuxmon report              # print live system report\n"
               "  linuxmon stop                # stop the daemon\n"
               "  linuxmon -c /etc/linuxmon/config.yaml start",
    )
    parser.add_argument(
        "-c", "--config",
        default="/etc/linuxmon/config.yaml",
        metavar="FILE",
        help="path to config file (default: /etc/linuxmon/config.yaml)",
    )

    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("start",  help="start the monitoring daemon")
    sub.add_parser("stop",   help="stop the running daemon")
    sub.add_parser("status", help="show daemon status")
    sub.add_parser("report", help="print a live system report and exit")

    args = parser.parse_args()

    try:
        config = load_config(args.config)
    except FileNotFoundError:
        print(f"error: config file not found: {args.config}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"error: failed to load config: {exc}", file=sys.stderr)
        sys.exit(1)

    dispatch = {
        "start":  cmd_start,
        "stop":   cmd_stop,
        "status": cmd_status,
        "report": cmd_report,
    }
    dispatch[args.command](config)


if __name__ == "__main__":
    main()
