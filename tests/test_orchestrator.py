from unittest.mock import patch, Mock, MagicMock
from meta_report.orchestrator import run_pipeline


def _make_transform_result(geos=None):
    from meta_report.models import TransformResult, GeoGroup, MetricRow, VerificationRow
    tr = Mock(spec=TransformResult)
    tr.date = "2026-03-07"
    tr.skipped_geo = 5
    tr.skipped_zero_spend = 3
    tr.verification = []
    if geos is None:
        geos = ["AR", "PE"]
    groups = {}
    for geo in geos:
        group = Mock(spec=GeoGroup)
        group.rows = [Mock(), Mock()]
        groups[geo] = group
    tr.geo_groups = groups
    return tr


def _make_write_result():
    return {
        "spreadsheet_id": "abc123",
        "spreadsheet_url": "https://docs.google.com/spreadsheets/d/abc123/edit",
        "filename": "META_Report_07-03-2026",
        "existed": True,
        "sheets_written": ["AR", "PE", "Верификация"],
    }


def test_pipeline_success_sends_telegram():
    transform_result = _make_transform_result()
    write_result = _make_write_result()

    with patch("meta_report.orchestrator.load_bm_tokens", return_value=[{"name": "BG5", "token": "tok"}]), \
         patch("meta_report.orchestrator.StatFetch") as MockFetch, \
         patch("meta_report.orchestrator.DataTransform") as MockTransform, \
         patch("meta_report.orchestrator.SheetsWriter") as MockWriter, \
         patch("meta_report.orchestrator.TelegramNotifier") as MockTelegram:

        MockFetch.return_value.run.return_value = Mock()
        MockTransform.return_value.run.return_value = transform_result
        MockWriter.return_value.run.return_value = write_result
        mock_tg = MockTelegram.return_value

        result = run_pipeline()

    assert result == write_result
    mock_tg.send_report.assert_called_once()
    call_kwargs = mock_tg.send_report.call_args[1]
    assert "AR" in call_kwargs["geos"]
    assert call_kwargs["campaigns"] == 4  # 2 rows per geo * 2 geos
    assert call_kwargs["skipped"] == 8    # skipped_geo + skipped_zero_spend


def test_pipeline_error_sends_telegram_error_and_reraises():
    with patch("meta_report.orchestrator.load_bm_tokens", side_effect=Exception("config missing")), \
         patch("meta_report.orchestrator.TelegramNotifier") as MockTelegram:

        mock_tg = MockTelegram.return_value

        try:
            run_pipeline()
            assert False, "Should have raised"
        except Exception as e:
            assert "config missing" in str(e)

    mock_tg.send_error.assert_called_once()
    call_args = mock_tg.send_error.call_args
    assert "pipeline" in call_args[1]["stage"] or "pipeline" in str(call_args)


def test_pipeline_passes_min_spend_to_transform():
    transform_result = _make_transform_result()

    with patch("meta_report.orchestrator.load_bm_tokens", return_value=[]), \
         patch("meta_report.orchestrator.StatFetch") as MockFetch, \
         patch("meta_report.orchestrator.DataTransform") as MockTransform, \
         patch("meta_report.orchestrator.SheetsWriter") as MockWriter, \
         patch("meta_report.orchestrator.TelegramNotifier"):

        MockFetch.return_value.run.return_value = Mock()
        MockTransform.return_value.run.return_value = transform_result
        MockWriter.return_value.run.return_value = _make_write_result()

        run_pipeline(min_spend=10.0)

    MockTransform.return_value.run.assert_called_once()
    _, kwargs = MockTransform.return_value.run.call_args
    assert kwargs.get("min_spend") == 10.0
