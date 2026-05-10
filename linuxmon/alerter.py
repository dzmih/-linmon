from __future__ import annotations

import logging
import smtplib
import time
from dataclasses import dataclass, field
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests

from .collector import SystemMetrics
from .config import Config

logger = logging.getLogger(__name__)


@dataclass
class _AlertState:
    last_sent: dict[str, float] = field(default_factory=dict)


class Alerter:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._state = _AlertState()

    def check_and_alert(self, metrics: SystemMetrics) -> list[str]:
        now = time.monotonic()
        thresholds = self._config.thresholds

        checks: list[tuple[str, str, bool]] = [
            (
                "cpu_high",
                f"CPU usage critical: {metrics.cpu.percent:.1f}%",
                metrics.cpu.percent >= thresholds.cpu_percent,
            ),
            (
                "memory_high",
                f"Memory usage critical: {metrics.memory.percent:.1f}%",
                metrics.memory.percent >= thresholds.memory_percent,
            ),
            (
                "load_high",
                f"Load average critical: {metrics.cpu.load_avg_1m:.2f}",
                metrics.cpu.load_avg_1m >= thresholds.load_average_1m,
            ),
        ]
        for disk in metrics.disks:
            checks.append((
                f"disk_{disk.path}",
                f"Disk usage critical on {disk.path}: {disk.percent:.1f}%",
                disk.percent >= thresholds.disk_percent,
            ))

        fired: list[str] = []
        for key, message, triggered in checks:
            if not triggered:
                continue
            if now - self._state.last_sent.get(key, 0.0) < self._config.alert_cooldown:
                continue
            self._state.last_sent[key] = now
            fired.append(message)
            self._dispatch(message)

        return fired

    def _dispatch(self, message: str) -> None:
        if self._config.telegram:
            self._send_telegram(message)
        if self._config.email:
            self._send_email(message)

    def _send_telegram(self, message: str) -> None:
        tg = self._config.telegram
        url = f"https://api.telegram.org/bot{tg.token}/sendMessage"
        try:
            resp = requests.post(
                url,
                json={"chat_id": tg.chat_id, "text": f"[linuxmon] {message}"},
                timeout=10,
            )
            resp.raise_for_status()
        except requests.RequestException as exc:
            logger.error("Telegram alert failed: %s", exc)

    def _send_email(self, message: str) -> None:
        em = self._config.email
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"[linuxmon] Alert: {message}"
        msg["From"] = em.from_addr
        msg["To"] = em.to_addr
        msg.attach(MIMEText(message, "plain"))

        try:
            if em.use_tls:
                with smtplib.SMTP_SSL(em.smtp_host, em.smtp_port, timeout=15) as smtp:
                    smtp.login(em.username, em.password)
                    smtp.send_message(msg)
            else:
                with smtplib.SMTP(em.smtp_host, em.smtp_port, timeout=15) as smtp:
                    smtp.starttls()
                    smtp.login(em.username, em.password)
                    smtp.send_message(msg)
        except smtplib.SMTPException as exc:
            logger.error("Email alert failed: %s", exc)
