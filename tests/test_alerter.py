from __future__ import annotations

import smtplib
from unittest.mock import MagicMock, patch

import pytest
import requests

from linuxmon.alerter import Alerter
from linuxmon.collector import CpuMetrics, DiskMetrics, MemoryMetrics, SwapMetrics, SystemMetrics
from linuxmon.config import Config, EmailConfig, TelegramConfig, ThresholdConfig


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _cfg(**overrides) -> Config:
    cfg = Config()
    for k, v in overrides.items():
        setattr(cfg, k, v)
    return cfg


def _metrics(
    cpu_pct: float = 10.0,
    mem_pct: float = 10.0,
    load: float = 0.5,
    disk_pct: float = 10.0,
) -> SystemMetrics:
    cpu = CpuMetrics(
        percent=cpu_pct,
        per_core=[cpu_pct],
        freq_mhz=None,
        temp_celsius=None,
        load_avg_1m=load,
        load_avg_5m=load,
        load_avg_15m=load,
    )
    mem = MemoryMetrics(
        total_gb=8.0,
        used_gb=mem_pct / 100 * 8.0,
        available_gb=8.0 * (1 - mem_pct / 100),
        percent=mem_pct,
    )
    swap = SwapMetrics(total_gb=2.0, used_gb=0.0, percent=0.0)
    disk = DiskMetrics(
        path="/",
        total_gb=100.0,
        used_gb=disk_pct,
        free_gb=100.0 - disk_pct,
        percent=disk_pct,
        read_mb_s=0.0,
        write_mb_s=0.0,
    )
    return SystemMetrics(
        timestamp=MagicMock(),
        cpu=cpu,
        memory=mem,
        swap=swap,
        disks=[disk],
        networks=[],
        top_processes=[],
    )


# ---------------------------------------------------------------------------
# Threshold checks
# ---------------------------------------------------------------------------

def test_no_alert_below_thresholds():
    cfg = _cfg(thresholds=ThresholdConfig(cpu_percent=90.0, memory_percent=90.0, disk_percent=90.0))
    alerter = Alerter(cfg)
    assert alerter.check_and_alert(_metrics(cpu_pct=50.0, mem_pct=50.0, disk_pct=50.0)) == []


def test_cpu_alert_fires_above_threshold():
    cfg = _cfg(thresholds=ThresholdConfig(cpu_percent=80.0), alert_cooldown=0)
    alerter = Alerter(cfg)
    alerts = alerter.check_and_alert(_metrics(cpu_pct=90.0))
    assert any("CPU" in a for a in alerts)


def test_memory_alert_fires_above_threshold():
    cfg = _cfg(thresholds=ThresholdConfig(memory_percent=80.0), alert_cooldown=0)
    alerter = Alerter(cfg)
    alerts = alerter.check_and_alert(_metrics(mem_pct=95.0))
    assert any("Memory" in a for a in alerts)


def test_disk_alert_fires_above_threshold():
    cfg = _cfg(thresholds=ThresholdConfig(disk_percent=80.0), alert_cooldown=0)
    alerter = Alerter(cfg)
    alerts = alerter.check_and_alert(_metrics(disk_pct=91.0))
    assert any("Disk" in a for a in alerts)


def test_load_alert_fires_above_threshold():
    cfg = _cfg(thresholds=ThresholdConfig(load_average_1m=2.0), alert_cooldown=0)
    alerter = Alerter(cfg)
    alerts = alerter.check_and_alert(_metrics(load=5.0))
    assert any("Load" in a or "load" in a for a in alerts)


def test_alert_at_exact_threshold():
    cfg = _cfg(thresholds=ThresholdConfig(cpu_percent=85.0), alert_cooldown=0)
    alerter = Alerter(cfg)
    alerts = alerter.check_and_alert(_metrics(cpu_pct=85.0))
    assert any("CPU" in a for a in alerts)


# ---------------------------------------------------------------------------
# Cooldown
# ---------------------------------------------------------------------------

def test_cooldown_suppresses_second_alert():
    cfg = _cfg(thresholds=ThresholdConfig(cpu_percent=80.0), alert_cooldown=300)
    alerter = Alerter(cfg)

    first = alerter.check_and_alert(_metrics(cpu_pct=90.0))
    second = alerter.check_and_alert(_metrics(cpu_pct=95.0))

    assert len(first) > 0
    assert len(second) == 0


def test_zero_cooldown_allows_every_alert():
    cfg = _cfg(thresholds=ThresholdConfig(cpu_percent=80.0), alert_cooldown=0)
    alerter = Alerter(cfg)

    first = alerter.check_and_alert(_metrics(cpu_pct=90.0))
    second = alerter.check_and_alert(_metrics(cpu_pct=90.0))

    assert len(first) > 0
    assert len(second) > 0


# ---------------------------------------------------------------------------
# Telegram dispatch
# ---------------------------------------------------------------------------

@patch("linuxmon.alerter.requests.post")
def test_telegram_called_when_configured(mock_post):
    mock_post.return_value = MagicMock(raise_for_status=MagicMock())

    cfg = _cfg(
        thresholds=ThresholdConfig(cpu_percent=80.0),
        alert_cooldown=0,
        telegram=TelegramConfig(token="tok123", chat_id="999"),
    )
    Alerter(cfg).check_and_alert(_metrics(cpu_pct=90.0))

    mock_post.assert_called_once()
    url = mock_post.call_args[0][0]
    assert "tok123" in url


@patch("linuxmon.alerter.requests.post")
def test_telegram_not_called_when_not_configured(mock_post):
    cfg = _cfg(thresholds=ThresholdConfig(cpu_percent=80.0), alert_cooldown=0)
    Alerter(cfg).check_and_alert(_metrics(cpu_pct=90.0))
    mock_post.assert_not_called()


@patch("linuxmon.alerter.requests.post", side_effect=requests.RequestException("network down"))
def test_telegram_failure_does_not_raise(mock_post):
    cfg = _cfg(
        thresholds=ThresholdConfig(cpu_percent=80.0),
        alert_cooldown=0,
        telegram=TelegramConfig(token="tok", chat_id="1"),
    )
    alerter = Alerter(cfg)
    alerts = alerter.check_and_alert(_metrics(cpu_pct=90.0))
    assert len(alerts) > 0


# ---------------------------------------------------------------------------
# Email dispatch
# ---------------------------------------------------------------------------

@patch("linuxmon.alerter.smtplib.SMTP_SSL")
def test_email_sent_via_ssl(mock_smtp_cls):
    mock_smtp = MagicMock()
    mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_smtp)
    mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

    cfg = _cfg(
        thresholds=ThresholdConfig(cpu_percent=80.0),
        alert_cooldown=0,
        email=EmailConfig(
            smtp_host="smtp.example.com",
            smtp_port=465,
            username="u",
            password="p",
            from_addr="a@b.com",
            to_addr="c@d.com",
            use_tls=True,
        ),
    )
    Alerter(cfg).check_and_alert(_metrics(cpu_pct=90.0))

    mock_smtp_cls.assert_called_once_with("smtp.example.com", 465, timeout=15)
    mock_smtp.login.assert_called_once_with("u", "p")
    mock_smtp.send_message.assert_called_once()


@patch("linuxmon.alerter.smtplib.SMTP")
def test_email_sent_via_starttls(mock_smtp_cls):
    mock_smtp = MagicMock()
    mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_smtp)
    mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

    cfg = _cfg(
        thresholds=ThresholdConfig(cpu_percent=80.0),
        alert_cooldown=0,
        email=EmailConfig(
            smtp_host="mail.example.com",
            smtp_port=587,
            username="u",
            password="p",
            from_addr="a@b.com",
            to_addr="c@d.com",
            use_tls=False,
        ),
    )
    Alerter(cfg).check_and_alert(_metrics(cpu_pct=90.0))

    mock_smtp_cls.assert_called_once_with("mail.example.com", 587, timeout=15)
    mock_smtp.starttls.assert_called_once()
    mock_smtp.login.assert_called_once_with("u", "p")


@patch("linuxmon.alerter.smtplib.SMTP_SSL", side_effect=smtplib.SMTPException("smtp error"))
def test_email_failure_does_not_raise(mock_smtp_cls):
    cfg = _cfg(
        thresholds=ThresholdConfig(cpu_percent=80.0),
        alert_cooldown=0,
        email=EmailConfig(
            smtp_host="smtp.fail.com", smtp_port=465,
            username="u", password="p",
            from_addr="a@b.com", to_addr="c@d.com",
        ),
    )
    alerter = Alerter(cfg)
    alerts = alerter.check_and_alert(_metrics(cpu_pct=90.0))
    assert len(alerts) > 0
