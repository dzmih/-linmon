from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import psutil

_BYTES_PER_GB = 1024**3
_BYTES_PER_MB = 1024**2


@dataclass
class CpuMetrics:
    percent: float
    per_core: list[float]
    freq_mhz: float | None
    temp_celsius: float | None
    load_avg_1m: float
    load_avg_5m: float
    load_avg_15m: float


@dataclass
class MemoryMetrics:
    total_gb: float
    used_gb: float
    available_gb: float
    percent: float


@dataclass
class SwapMetrics:
    total_gb: float
    used_gb: float
    percent: float


@dataclass
class DiskMetrics:
    path: str
    total_gb: float
    used_gb: float
    free_gb: float
    percent: float
    read_mb_s: float
    write_mb_s: float


@dataclass
class NetworkMetrics:
    interface: str
    bytes_sent: int
    bytes_recv: int
    packets_sent: int
    packets_recv: int
    errors_in: int
    errors_out: int


@dataclass
class ProcessInfo:
    pid: int
    name: str
    cpu_percent: float
    mem_percent: float
    status: str


@dataclass
class SystemMetrics:
    timestamp: datetime
    cpu: CpuMetrics
    memory: MemoryMetrics
    swap: SwapMetrics
    disks: list[DiskMetrics]
    networks: list[NetworkMetrics]
    top_processes: list[ProcessInfo]


class MetricsCollector:
    def __init__(self, top_n: int = 10) -> None:
        self._top_n = top_n
        self._disk_io_prev: dict[str, tuple[int, int, float]] = {}

    def collect(self) -> SystemMetrics:
        return SystemMetrics(
            timestamp=datetime.now(timezone.utc),
            cpu=self._collect_cpu(),
            memory=self._collect_memory(),
            swap=self._collect_swap(),
            disks=self._collect_disks(),
            networks=self._collect_networks(),
            top_processes=self._collect_processes(),
        )

    def _collect_cpu(self) -> CpuMetrics:
        temp: float | None = None
        try:
            all_temps = psutil.sensors_temperatures()
            if all_temps:
                for sensor in ("coretemp", "cpu_thermal", "k10temp", "zenpower"):
                    if sensor in all_temps and all_temps[sensor]:
                        temp = all_temps[sensor][0].current
                        break
        except (AttributeError, NotImplementedError):
            pass

        freq = psutil.cpu_freq()
        load = psutil.getloadavg()
        percent = psutil.cpu_percent(interval=1)
        per_core: list[float] = psutil.cpu_percent(percpu=True)  # type: ignore[assignment]

        return CpuMetrics(
            percent=percent,
            per_core=per_core,
            freq_mhz=freq.current if freq else None,
            temp_celsius=temp,
            load_avg_1m=load[0],
            load_avg_5m=load[1],
            load_avg_15m=load[2],
        )

    def _collect_memory(self) -> MemoryMetrics:
        vm = psutil.virtual_memory()
        return MemoryMetrics(
            total_gb=vm.total / _BYTES_PER_GB,
            used_gb=vm.used / _BYTES_PER_GB,
            available_gb=vm.available / _BYTES_PER_GB,
            percent=vm.percent,
        )

    def _collect_swap(self) -> SwapMetrics:
        sw = psutil.swap_memory()
        return SwapMetrics(
            total_gb=sw.total / _BYTES_PER_GB,
            used_gb=sw.used / _BYTES_PER_GB,
            percent=sw.percent,
        )

    def _collect_disks(self) -> list[DiskMetrics]:
        result: list[DiskMetrics] = []
        now = datetime.now(timezone.utc).timestamp()

        try:
            io_counters = psutil.disk_io_counters(perdisk=True) or {}
        except Exception:
            io_counters = {}

        for part in psutil.disk_partitions(all=False):
            if not part.mountpoint:
                continue
            try:
                usage = psutil.disk_usage(part.mountpoint)
            except PermissionError:
                continue

            read_mb_s = 0.0
            write_mb_s = 0.0
            dev = part.device.split("/")[-1]

            if dev in io_counters:
                io = io_counters[dev]
                if dev in self._disk_io_prev:
                    prev_read, prev_write, prev_time = self._disk_io_prev[dev]
                    dt = now - prev_time
                    if dt > 0:
                        read_mb_s = (io.read_bytes - prev_read) / dt / _BYTES_PER_MB
                        write_mb_s = (io.write_bytes - prev_write) / dt / _BYTES_PER_MB
                self._disk_io_prev[dev] = (io.read_bytes, io.write_bytes, now)

            result.append(
                DiskMetrics(
                    path=part.mountpoint,
                    total_gb=usage.total / _BYTES_PER_GB,
                    used_gb=usage.used / _BYTES_PER_GB,
                    free_gb=usage.free / _BYTES_PER_GB,
                    percent=usage.percent,
                    read_mb_s=round(read_mb_s, 2),
                    write_mb_s=round(write_mb_s, 2),
                )
            )

        return result

    def _collect_networks(self) -> list[NetworkMetrics]:
        counters = psutil.net_io_counters(pernic=True) or {}
        return [
            NetworkMetrics(
                interface=iface,
                bytes_sent=io.bytes_sent,
                bytes_recv=io.bytes_recv,
                packets_sent=io.packets_sent,
                packets_recv=io.packets_recv,
                errors_in=io.errin,
                errors_out=io.errout,
            )
            for iface, io in counters.items()
            if iface != "lo"
        ]

    def _collect_processes(self) -> list[ProcessInfo]:
        procs: list[ProcessInfo] = []
        for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "status"]):
            try:
                info = proc.info
                procs.append(
                    ProcessInfo(
                        pid=info["pid"],
                        name=info["name"] or "unknown",
                        cpu_percent=info["cpu_percent"] or 0.0,
                        mem_percent=info["memory_percent"] or 0.0,
                        status=info["status"] or "unknown",
                    )
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        return sorted(procs, key=lambda p: p.cpu_percent, reverse=True)[: self._top_n]
