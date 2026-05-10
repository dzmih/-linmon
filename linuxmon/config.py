from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class TelegramConfig:
    token: str
    chat_id: str


@dataclass
class EmailConfig:
    smtp_host: str
    smtp_port: int
    username: str
    password: str
    from_addr: str
    to_addr: str
    use_tls: bool = True


@dataclass
class ThresholdConfig:
    cpu_percent: float = 85.0
    memory_percent: float = 90.0
    disk_percent: float = 90.0
    load_average_1m: float = 4.0


@dataclass
class Config:
    poll_interval: int = 30
    alert_cooldown: int = 300
    retention_days: int = 7
    log_file: str = "/var/log/linuxmon/linuxmon.log"
    pid_file: str = "/run/linuxmon/linuxmon.pid"
    db_file: str = "/var/lib/linuxmon/linuxmon.db"
    top_processes: int = 10
    thresholds: ThresholdConfig = field(default_factory=ThresholdConfig)
    telegram: TelegramConfig | None = None
    email: EmailConfig | None = None


def load_config(path: str | Path) -> Config:
    with open(path) as fh:
        raw: dict = yaml.safe_load(fh) or {}

    thresholds = ThresholdConfig(**raw.get("thresholds", {}))

    telegram: TelegramConfig | None = None
    if tg := raw.get("telegram"):
        telegram = TelegramConfig(**tg)

    email: EmailConfig | None = None
    if em := raw.get("email"):
        email = EmailConfig(**em)

    return Config(
        poll_interval=raw.get("poll_interval", 30),
        alert_cooldown=raw.get("alert_cooldown", 300),
        retention_days=raw.get("retention_days", 7),
        log_file=raw.get("log_file", "/var/log/linuxmon/linuxmon.log"),
        pid_file=raw.get("pid_file", "/run/linuxmon/linuxmon.pid"),
        db_file=raw.get("db_file", "/var/lib/linuxmon/linuxmon.db"),
        top_processes=raw.get("top_processes", 10),
        thresholds=thresholds,
        telegram=telegram,
        email=email,
    )
