# linuxmon

![Python](https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)
![Platform](https://img.shields.io/badge/platform-Linux-lightgrey?logo=linux)
![Build](https://img.shields.io/github/actions/workflow/status/yourusername/linuxmon/ci.yml?branch=main&label=CI)
![Code style](https://img.shields.io/badge/code%20style-ruff-black)

A lightweight, production-ready Linux system monitoring daemon that collects CPU, memory, disk, network, and process metrics, stores them in SQLite, and fires alerts via **Telegram** and/or **email** when configurable thresholds are exceeded. Designed to run as a **systemd** service.

---

## Features

- **Metrics** — CPU (per-core, frequency, temperature, load average), RAM, swap, per-mount disk I/O, per-interface network counters, top processes by CPU
- **Storage** — SQLite with automatic 7-day retention cleanup (zero extra dependencies)
- **Alerts** — Telegram Bot API and SMTP email; per-alert cooldown prevents notification storms
- **Config** — single YAML file: thresholds, polling interval, cooldown, file paths
- **Daemon** — runs in the foreground under systemd (`Type=notify`); `sd_notify` ready
- **CLI** — `linuxmon start | stop | status | report`
- **Logging** — rotating file handler (10 MB × 5 files) + stdout
- **Hardened** — `PrivateTmp`, `NoNewPrivileges`, `ProtectSystem=strict` in the unit file

---

## Requirements

| Dependency | Version |
|---|---|
| Python | ≥ 3.10 |
| psutil | ≥ 5.9 |
| PyYAML | ≥ 6.0 |
| requests | ≥ 2.28 |

---

## Installation

### 1 — Clone and install

```bash
git clone https://github.com/yourusername/linuxmon.git
cd linuxmon
pip install .
```

### 2 — Create system user and directories

```bash
useradd --system --no-create-home --shell /sbin/nologin linuxmon

install -d -m 755 -o linuxmon -g linuxmon /etc/linuxmon
install -d -m 755 -o linuxmon -g linuxmon /var/log/linuxmon
install -d -m 755 -o linuxmon -g linuxmon /var/lib/linuxmon
install -d -m 755 -o linuxmon -g linuxmon /run/linuxmon
```

### 3 — Write config

```bash
cp config.example.yaml /etc/linuxmon/config.yaml
$EDITOR /etc/linuxmon/config.yaml
```

### 4 — Install systemd unit

```bash
cp linuxmon.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now linuxmon
```

### 5 — Verify

```bash
linuxmon status
linuxmon report
journalctl -u linuxmon -f
```

---

## Configuration

```yaml
poll_interval: 30          # seconds between metric collections
alert_cooldown: 300        # seconds between repeated alerts for the same trigger
retention_days: 7          # days of history kept in SQLite
log_file: /var/log/linuxmon/linuxmon.log
pid_file: /run/linuxmon/linuxmon.pid
db_file:  /var/lib/linuxmon/linuxmon.db
top_processes: 10          # number of top-CPU processes to record

thresholds:
  cpu_percent:    85.0
  memory_percent: 90.0
  disk_percent:   90.0
  load_average_1m: 4.0

telegram:
  token:   "7123456789:AABBccDDeeFF..."
  chat_id: "-1001234567890"

email:
  smtp_host: smtp.gmail.com
  smtp_port: 465
  username:  you@gmail.com
  password:  "app-password"
  from_addr: you@gmail.com
  to_addr:   alerts@yourdomain.com
  use_tls:   true
```

Both `telegram` and `email` blocks are optional; omit either to disable that channel.

---

## CLI Reference

```
linuxmon [-c CONFIG] <command>

Commands:
  start    Start the monitoring daemon
  stop     Stop the running daemon (sends SIGTERM, waits up to 30 s)
  status   Print running / not running and exit with appropriate code
  report   Collect a live snapshot and print a formatted report

Options:
  -c, --config FILE   Path to YAML config (default: /etc/linuxmon/config.yaml)
```

### Example output — `linuxmon report`

```
=== linuxmon Live Report ===

  CPU      12.4%   load: 0.45 / 0.38 / 0.31
  Temp     54.0 °C
  Freq     3600 MHz
  Memory   41.2%   3.3 / 8.0 GB
  Swap      0.0%   0.0 / 2.0 GB

  Disks
    /                  [########------------]  42.1%  42.1/100.0 GB  R:0.0 W:0.2 MB/s
    /boot/efi          [#-------------------]   5.3%   0.0/0.5 GB   R:0.0 W:0.0 MB/s

  Network
    eth0          rx      1,234,567,890 B   tx        987,654,321 B

  Top Processes (by CPU)
        1  systemd              cpu=  0.0%  mem=  0.1%  sleeping
     1234  python3              cpu= 12.4%  mem=  1.8%  running
```

---

## Running Tests

```bash
pip install ".[dev]"
pytest -v --tb=short
```

---

## Project Structure

```
linuxmon/
├── linuxmon/
│   ├── __init__.py       # package version
│   ├── collector.py      # psutil metric collection (dataclasses)
│   ├── storage.py        # SQLite persistence with auto-cleanup
│   ├── alerter.py        # Telegram + SMTP dispatcher with cooldown
│   ├── config.py         # YAML → typed dataclass config loader
│   └── daemon.py         # main loop, PID management, sd_notify, CLI
├── tests/
│   ├── test_collector.py # 12 unit tests (mocked psutil)
│   └── test_alerter.py   # 12 unit tests (mocked requests/smtplib)
├── config.example.yaml
├── linuxmon.service       # systemd unit (hardened)
├── setup.py
└── README.md
```

---

## Screenshot

> _Add a screenshot or terminal recording here (e.g. via [asciinema](https://asciinema.org/))._

---

## License

[MIT](LICENSE)
