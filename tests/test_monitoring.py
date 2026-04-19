import time
import threading
from unittest.mock import Mock, MagicMock
from meta_report.monitoring import MonitoringWorker


def test_worker_starts_and_stops():
    pipeline = Mock(return_value=Mock(geo_groups={}))
    notify = Mock()
    worker = MonitoringWorker(pipeline_fn=pipeline, notify_fn=notify)
    worker.start(period_minutes=999)  # long period so it won't actually run pipeline
    assert worker.is_running
    worker.stop()
    assert not worker.is_running


def test_set_period_updates_value():
    pipeline = Mock(return_value=Mock(geo_groups={}))
    notify = Mock()
    worker = MonitoringWorker(pipeline_fn=pipeline, notify_fn=notify)
    worker.set_period(15)
    assert worker.period_minutes == 15


def test_double_start_is_safe():
    pipeline = Mock(return_value=Mock(geo_groups={}))
    notify = Mock()
    worker = MonitoringWorker(pipeline_fn=pipeline, notify_fn=notify)
    worker.start(period_minutes=999)
    worker.start(period_minutes=999)  # should not raise
    assert worker.is_running
    worker.stop()


def test_summary_format():
    pipeline = Mock()
    notify = Mock()
    worker = MonitoringWorker(pipeline_fn=pipeline, notify_fn=notify)

    # Build a mock TransformResult with MetricRow-compatible totals
    totals = MagicMock()
    totals.spend = 1234.56
    totals.purchases = 45
    totals.cpa = 27.45
    totals.registrations = 123
    totals.cpr = 10.04
    totals.leads = 456
    totals.cpi = 2.71
    totals.link_clicks = 7890
    totals.cpc = 0.156

    group = MagicMock()
    group.totals = totals

    result = MagicMock()
    result.geo_groups = {"AR": group}

    worker._send_summary(result)

    assert notify.called
    text = notify.call_args[0][0]
    assert "AR" in text
    # timestamp line present
    assert "\U0001f4ca" in text
