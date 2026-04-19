import pytest
from unittest.mock import MagicMock, patch
from meta_report.models import TransformResult


def _empty_tr(date="2026-03-10"):
    return TransformResult(geo_groups={}, verification=[], date=date,
                           skipped_geo=0, skipped_zero_spend=0)


def test_filename_format():
    from meta_report.custom_report_writer import _custom_filename
    assert _custom_filename("2026-03-10") == "Custom_Report_10-03-2026"


def test_filename_format_different_date():
    from meta_report.custom_report_writer import _custom_filename
    assert _custom_filename("2026-01-05") == "Custom_Report_05-01-2026"


def test_custom_report_does_not_write_thresholds_sheet():
    """CustomReportWriter must NOT call _write_thresholds_sheet."""
    from meta_report.custom_report_writer import CustomReportWriter

    writer = CustomReportWriter.__new__(CustomReportWriter)
    writer.sheets = MagicMock()
    writer.drive = MagicMock()
    writer.drive.files.return_value.list.return_value.execute.return_value = {"files": []}
    writer.drive.files.return_value.create.return_value.execute.return_value = {"id": "new_id"}
    writer.sheets.get.return_value.execute.return_value = {
        "sheets": [{"properties": {"sheetId": 0, "title": "Лист1"}}]
    }

    called = []
    with patch.object(writer, '_write_geo_sheet', lambda *a, **kw: None), \
         patch.object(writer, '_write_verification_sheet', lambda *a, **kw: None), \
         patch.object(writer, '_write_thresholds_sheet',
                      side_effect=lambda *a, **kw: called.append("пороги")):
        writer.run(_empty_tr())

    assert "пороги" not in called, "_write_thresholds_sheet should not be called for custom reports"


def test_custom_report_url_in_result():
    from meta_report.custom_report_writer import CustomReportWriter

    writer = CustomReportWriter.__new__(CustomReportWriter)
    writer.sheets = MagicMock()
    writer.drive = MagicMock()
    writer.drive.files.return_value.list.return_value.execute.return_value = {"files": []}
    writer.drive.files.return_value.create.return_value.execute.return_value = {"id": "cust_123"}
    writer.sheets.get.return_value.execute.return_value = {
        "sheets": [{"properties": {"sheetId": 0, "title": "Лист1"}}]
    }

    with patch.object(writer, '_write_geo_sheet', lambda *a, **kw: None), \
         patch.object(writer, '_write_verification_sheet', lambda *a, **kw: None):
        result = writer.run(_empty_tr())

    assert "cust_123" in result["spreadsheet_url"]
    assert result["filename"] == "Custom_Report_10-03-2026"
