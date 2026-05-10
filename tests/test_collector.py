from __future__ import annotations

from unittest.mock import MagicMock, PropertyMock, patch

import pytest

from linuxmon.collector import MetricsCollector


@pytest.fixture
def collector() -> MetricsCollector:
    return MetricsCollector(top_n=5)


def _vm(**kwargs):
    defaults = dict(total=8 * 1024**3, used=4 * 1024**3, available=4 * 1024**3, percent=50.0)
    defaults.update(kwargs)
    return MagicMock(**defaults)


# ---------------------------------------------------------------------------
# CPU
# ---------------------------------------------------------------------------

@patch("linuxmon.collector.psutil.sensors_temperatures", return_value={}, create=True)
@patch("linuxmon.collector.psutil.getloadavg", return_value=(1.5, 1.2, 0.8))
@patch("linuxmon.collector.psutil.cpu_freq", return_value=MagicMock(current=3600.0))
@patch("linuxmon.collector.psutil.cpu_percent")
def test_collect_cpu_basic(mock_cpu, mock_freq, mock_load, mock_temp, collector):
    mock_cpu.side_effect = [45.0, [40.0, 50.0]]
    cpu = collector._collect_cpu()

    assert cpu.percent == 45.0
    assert cpu.per_core == [40.0, 50.0]
    assert cpu.load_avg_1m == 1.5
    assert cpu.load_avg_5m == 1.2
    assert cpu.load_avg_15m == 0.8
    assert cpu.freq_mhz == 3600.0
    assert cpu.temp_celsius is None


@patch("linuxmon.collector.psutil.sensors_temperatures",
       return_value={"coretemp": [MagicMock(current=72.5)]}, create=True)
@patch("linuxmon.collector.psutil.getloadavg", return_value=(0.5, 0.4, 0.3))
@patch("linuxmon.collector.psutil.cpu_freq", return_value=None)
@patch("linuxmon.collector.psutil.cpu_percent")
def test_collect_cpu_reads_temperature(mock_cpu, mock_freq, mock_load, mock_temp, collector):
    mock_cpu.side_effect = [30.0, []]
    cpu = collector._collect_cpu()
    assert cpu.temp_celsius == 72.5
    assert cpu.freq_mhz is None


@patch("linuxmon.collector.psutil.sensors_temperatures", side_effect=AttributeError, create=True)
@patch("linuxmon.collector.psutil.getloadavg", return_value=(0.0, 0.0, 0.0))
@patch("linuxmon.collector.psutil.cpu_freq", return_value=None)
@patch("linuxmon.collector.psutil.cpu_percent")
def test_collect_cpu_no_sensors(mock_cpu, mock_freq, mock_load, mock_temp, collector):
    mock_cpu.side_effect = [10.0, []]
    cpu = collector._collect_cpu()
    assert cpu.temp_celsius is None


# ---------------------------------------------------------------------------
# Memory & Swap
# ---------------------------------------------------------------------------

@patch("linuxmon.collector.psutil.virtual_memory")
def test_collect_memory(mock_vm, collector):
    mock_vm.return_value = _vm()
    mem = collector._collect_memory()

    assert mem.percent == 50.0
    assert abs(mem.total_gb - 8.0) < 0.01
    assert abs(mem.used_gb - 4.0) < 0.01
    assert abs(mem.available_gb - 4.0) < 0.01


@patch("linuxmon.collector.psutil.swap_memory",
       return_value=MagicMock(total=2 * 1024**3, used=512 * 1024**2, percent=25.0))
def test_collect_swap(mock_sw, collector):
    swap = collector._collect_swap()
    assert swap.percent == 25.0
    assert abs(swap.total_gb - 2.0) < 0.01


# ---------------------------------------------------------------------------
# Disks
# ---------------------------------------------------------------------------

@patch("linuxmon.collector.psutil.disk_io_counters", return_value={})
@patch("linuxmon.collector.psutil.disk_usage")
@patch("linuxmon.collector.psutil.disk_partitions")
def test_collect_disks_basic(mock_parts, mock_usage, mock_io, collector):
    mock_parts.return_value = [MagicMock(mountpoint="/", device="/dev/sda1", fstype="ext4")]
    mock_usage.return_value = MagicMock(
        total=100 * 1024**3, used=60 * 1024**3, free=40 * 1024**3, percent=60.0
    )

    disks = collector._collect_disks()

    assert len(disks) == 1
    assert disks[0].path == "/"
    assert disks[0].percent == 60.0
    assert abs(disks[0].total_gb - 100.0) < 0.01
    assert disks[0].read_mb_s == 0.0


@patch("linuxmon.collector.psutil.disk_io_counters", return_value={})
@patch("linuxmon.collector.psutil.disk_usage", side_effect=PermissionError)
@patch("linuxmon.collector.psutil.disk_partitions")
def test_collect_disks_skips_permission_error(mock_parts, mock_usage, mock_io, collector):
    mock_parts.return_value = [MagicMock(mountpoint="/secret", device="/dev/dm-0", fstype="ext4")]
    disks = collector._collect_disks()
    assert disks == []


@patch("linuxmon.collector.psutil.disk_io_counters", return_value={})
@patch("linuxmon.collector.psutil.disk_partitions")
def test_collect_disks_skips_empty_mountpoint(mock_parts, mock_io, collector):
    mock_parts.return_value = [MagicMock(mountpoint="", device="/dev/sda1", fstype="ext4")]
    disks = collector._collect_disks()
    assert disks == []


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------

@patch("linuxmon.collector.psutil.net_io_counters")
def test_collect_networks_excludes_loopback(mock_net, collector):
    mock_net.return_value = {
        "lo":   MagicMock(bytes_sent=100, bytes_recv=200, packets_sent=1, packets_recv=2, errin=0, errout=0),
        "eth0": MagicMock(bytes_sent=999, bytes_recv=888, packets_sent=5, packets_recv=6, errin=0, errout=0),
    }
    nets = collector._collect_networks()
    assert len(nets) == 1
    assert nets[0].interface == "eth0"
    assert nets[0].bytes_sent == 999


# ---------------------------------------------------------------------------
# Processes
# ---------------------------------------------------------------------------

@patch("linuxmon.collector.psutil.process_iter")
def test_collect_processes_sorted_by_cpu(mock_iter, collector):
    mock_iter.return_value = [
        MagicMock(info={"pid": 1, "name": "low",  "cpu_percent": 5.0,  "memory_percent": 1.0, "status": "running"}),
        MagicMock(info={"pid": 2, "name": "high", "cpu_percent": 80.0, "memory_percent": 5.0, "status": "running"}),
        MagicMock(info={"pid": 3, "name": "mid",  "cpu_percent": 30.0, "memory_percent": 2.0, "status": "sleeping"}),
    ]
    procs = collector._collect_processes()

    assert procs[0].name == "high"
    assert procs[1].name == "mid"
    assert procs[2].name == "low"


@patch("linuxmon.collector.psutil.process_iter")
def test_collect_processes_truncates_to_top_n(mock_iter, collector):
    mock_iter.return_value = [
        MagicMock(info={"pid": i, "name": f"proc{i}", "cpu_percent": float(i),
                        "memory_percent": 0.1, "status": "running"})
        for i in range(20)
    ]
    procs = collector._collect_processes()
    assert len(procs) == collector._top_n


@patch("linuxmon.collector.psutil.process_iter")
def test_collect_processes_handles_no_such_process(mock_iter, collector):
    import psutil as _psutil

    gone = MagicMock()
    type(gone).info = PropertyMock(side_effect=_psutil.NoSuchProcess(pid=99))

    good = MagicMock(info={"pid": 1, "name": "ok", "cpu_percent": 1.0, "memory_percent": 0.1, "status": "running"})
    mock_iter.return_value = [gone, good]

    procs = collector._collect_processes()
    assert len(procs) == 1
    assert procs[0].name == "ok"
