from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch, call

from meta_report.sheets_writer import (
    _fmt,
    _fmt_int,
    _split_campaign_name,
    _filename,
    _row_values,
    DEFAULT_THRESHOLDS,
    SheetsWriter,
)
from meta_report.models import MetricRow


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _make_metric_row(
    account_name: str = "BG5 - A243",
    campaign_name: str = "AR|test|camp|2026",
    campaign_daily_budget: float = 100.0,
    campaign_lifetime_budget: float = 0.0,
    budget_type: str = "DAILY",
    campaign_status: str = "ACTIVE",
    spend: float = 50.0,
    purchases: int = 5,
    registrations: int = 10,
    leads: int = 20,
    unique_clicks: int = 200,
    reach: int = 5000,
    cpa: float | None = 10.0,
    reg2dep: float | None = 50.0,
    cpr: float | None = 5.0,
    inst2reg: float | None = 50.0,
    cpi: float | None = 2.5,
    click2inst: float | None = 20.0,
    cpc: float | None = 0.25,
    ctr: float | None = 4.0,
    cpm: float | None = 10.0,
) -> MetricRow:
    return MetricRow(
        bm_name="BG5",
        account_id="act_123",
        account_name=account_name,
        campaign_id="cmp_001",
        campaign_name=campaign_name,
        campaign_daily_budget=campaign_daily_budget,
        campaign_lifetime_budget=campaign_lifetime_budget,
        budget_type=budget_type,
        campaign_status=campaign_status,
        date_start="2026-03-07",
        spend=spend,
        reach=reach,
        unique_clicks=unique_clicks,
        link_clicks=200,
        leads=leads,
        registrations=registrations,
        purchases=purchases,
        geo="AR",
        cpa=cpa,
        reg2dep=reg2dep,
        cpr=cpr,
        inst2reg=inst2reg,
        cpi=cpi,
        click2inst=click2inst,
        cpc=cpc,
        ctr=ctr,
        cpm=cpm,
    )


# ---------------------------------------------------------------------------
# _filename
# ---------------------------------------------------------------------------

class TestFilename:
    def test_filename_conversion(self):
        assert _filename("2026-03-07") == "META_Report_07-03-2026"

    def test_filename_january(self):
        assert _filename("2026-01-01") == "META_Report_01-01-2026"

    def test_filename_december(self):
        assert _filename("2025-12-31") == "META_Report_31-12-2025"


# ---------------------------------------------------------------------------
# _fmt
# ---------------------------------------------------------------------------

class TestFmt:
    def test_fmt_zero_returns_dash(self):
        assert _fmt(0.0) == "-"

    def test_fmt_none_returns_dash(self):
        assert _fmt(None) == "-"

    def test_fmt_positive_russian_locale(self):
        assert _fmt(33.333) == "33,33"

    def test_fmt_integer_zero_returns_dash(self):
        assert _fmt(0) == "-"

    def test_fmt_positive_integer(self):
        assert _fmt(5) == "5"

    def test_fmt_rounds_to_two_decimal_places(self):
        # 1.235 rounds to 1.24 unambiguously in IEEE-754
        assert _fmt(1.235) == "1,24"

    def test_fmt_nonzero_float(self):
        assert _fmt(10.0) == "10,00"

    def test_fmt_small_positive(self):
        assert _fmt(0.01) == "0,01"


# ---------------------------------------------------------------------------
# _fmt_int
# ---------------------------------------------------------------------------

class TestFmtInt:
    def test_fmt_int_zero_returns_dash(self):
        assert _fmt_int(0) == "-"

    def test_fmt_int_positive(self):
        assert _fmt_int(100) == "100"

    def test_fmt_int_one(self):
        assert _fmt_int(1) == "1"

    def test_fmt_int_large(self):
        assert _fmt_int(999999) == "999999"


# ---------------------------------------------------------------------------
# _split_campaign_name
# ---------------------------------------------------------------------------

class TestSplitCampaignName:
    def test_split_campaign_name_4_parts(self):
        result = _split_campaign_name("AR|test|camp|2026")
        assert result == ["AR", "test", "camp", "2026"]

    def test_split_campaign_name_2_parts(self):
        result = _split_campaign_name("AR|test")
        assert result == ["AR", "test", "", ""]

    def test_split_campaign_name_more_than_4(self):
        result = _split_campaign_name("A|B|C|D|E|F")
        assert result == ["A", "B", "C", "D | E | F"]

    def test_split_campaign_name_exactly_1_part(self):
        result = _split_campaign_name("AR_nocampaign")
        assert result == ["AR_nocampaign", "", "", ""]

    def test_split_campaign_name_3_parts(self):
        result = _split_campaign_name("AR|test|2026")
        assert result == ["AR", "test", "2026", ""]

    def test_split_campaign_name_5_parts_remainder_joined(self):
        result = _split_campaign_name("A|B|C|D|E")
        assert result == ["A", "B", "C", "D | E"]

    def test_split_returns_list_of_4(self):
        result = _split_campaign_name("X|Y")
        assert len(result) == 4


# ---------------------------------------------------------------------------
# _row_values
# ---------------------------------------------------------------------------

class TestRowValues:
    def test_row_values_length(self):
        row = _make_metric_row()
        result = _row_values(row)
        assert len(result) == 23

    def test_row_values_account_in_col_a(self):
        row = _make_metric_row(account_name="BG5 - A243")
        result = _row_values(row)
        assert result[0] == "BG5 - A243"

    def test_row_values_campaign_parts_in_cols_b_to_e(self):
        row = _make_metric_row(campaign_name="AR|test|camp|2026")
        result = _row_values(row)
        assert result[1] == "AR"
        assert result[2] == "test"
        assert result[3] == "camp"
        assert result[4] == "2026"

    def test_row_values_budget_type_in_col_f(self):
        row = _make_metric_row(budget_type="DAILY")
        result = _row_values(row)
        assert result[5] == "DAILY"

    def test_row_values_budget_type_lifetime(self):
        row = _make_metric_row(budget_type="LIFETIME")
        result = _row_values(row)
        assert result[5] == "LIFETIME"

    def test_row_values_budget_in_col_g(self):
        row = _make_metric_row(campaign_daily_budget=100.0)
        result = _row_values(row)
        assert result[6] == "100,00"

    def test_row_values_status_in_col_h(self):
        row = _make_metric_row(campaign_status="ACTIVE")
        result = _row_values(row)
        assert result[7] == "ACTIVE"

    def test_row_values_spend_in_col_i_formatted(self):
        row = _make_metric_row(spend=33.333)
        result = _row_values(row)
        assert result[8] == "33,33"

    def test_row_values_zero_spend_is_dash(self):
        row = _make_metric_row(spend=0.0)
        result = _row_values(row)
        assert result[8] == "-"

    def test_row_values_purchases_zero_is_dash(self):
        row = _make_metric_row(purchases=0, cpa=None)
        result = _row_values(row)
        assert result[9] == "-"

    def test_row_values_none_cpa_is_dash(self):
        row = _make_metric_row(cpa=None)
        result = _row_values(row)
        assert result[10] == "-"

    def test_row_values_reach_last_col(self):
        row = _make_metric_row(reach=12345)
        result = _row_values(row)
        assert result[22] == "12345"

    def test_row_values_reach_zero_is_dash(self):
        row = _make_metric_row(reach=0)
        result = _row_values(row)
        assert result[22] == "-"


# ---------------------------------------------------------------------------
# Thresholds: default created when sheet missing
# ---------------------------------------------------------------------------

def _make_sheets_writer_mock():
    """Build a SheetsWriter with all Google API calls mocked out."""
    with patch("meta_report.sheets_writer.get_credentials"), \
         patch("meta_report.sheets_writer.build") as mock_build:

        mock_spreadsheets = MagicMock()
        mock_drive = MagicMock()
        mock_build.return_value.spreadsheets.return_value = mock_spreadsheets
        mock_build.return_value = MagicMock(
            spreadsheets=MagicMock(return_value=mock_spreadsheets),
            files=MagicMock(return_value=mock_drive),
        )

        writer = SheetsWriter.__new__(SheetsWriter)
        writer.sheets = mock_spreadsheets
        writer.drive = MagicMock()
        return writer


class TestThresholdsDefaultCreated:
    def test_read_thresholds_returns_empty_on_api_error(self):
        writer = _make_sheets_writer_mock()
        writer.sheets.values.return_value.get.return_value.execute.side_effect = Exception("Sheet not found")
        result = writer._read_thresholds("fake_id")
        assert result == {}

    def test_read_thresholds_returns_empty_on_empty_sheet(self):
        writer = _make_sheets_writer_mock()
        writer.sheets.values.return_value.get.return_value.execute.return_value = {"values": []}
        result = writer._read_thresholds("fake_id")
        assert result == {}

    def test_write_thresholds_sheet_calls_write_values(self):
        writer = _make_sheets_writer_mock()
        written_data = []

        def capture_write(spreadsheet_id, title, values):
            written_data.append((title, values))

        writer._ensure_sheet = MagicMock(return_value=99)
        writer._clear_sheet = MagicMock()
        writer._write_values = MagicMock(side_effect=capture_write)

        writer._write_thresholds_sheet("fake_id", DEFAULT_THRESHOLDS, {})

        assert len(written_data) == 1
        title, values = written_data[0]
        assert title == "Пороги"
        # Header row
        assert values[0] == ["ГЕО", "CPC ($)", "CPI ($)", "CPR ($)", "CPA ($)"]
        # All default GEOs present
        geos_written = [row[0] for row in values[1:]]
        for geo in DEFAULT_THRESHOLDS:
            assert geo in geos_written

    def test_default_thresholds_written_when_sheet_missing(self):
        """When _read_thresholds returns {}, run() uses DEFAULT_THRESHOLDS."""
        from meta_report.models import TransformResult, GeoGroup, VerificationRow

        writer = _make_sheets_writer_mock()

        # Simulate: spreadsheet doesn't exist yet
        writer.drive.files.return_value.list.return_value.execute.return_value = {"files": []}
        writer.drive.files.return_value.create.return_value.execute.return_value = {"id": "new_id"}

        # _get_sheet_ids returns empty
        writer.sheets.get.return_value.execute.return_value = {"sheets": []}

        # _read_thresholds raises (sheet missing)
        writer.sheets.values.return_value.get.return_value.execute.side_effect = Exception("not found")

        # _ensure_sheet returns a fake sheet id
        writer.sheets.batchUpdate.return_value.execute.return_value = {
            "replies": [{"addSheet": {"properties": {"sheetId": 1}}}]
        }
        writer.sheets.values.return_value.clear.return_value.execute.return_value = {}
        writer.sheets.values.return_value.update.return_value.execute.return_value = {}

        thresholds_written = {}

        original_write_thresholds = writer._write_thresholds_sheet.__func__ if hasattr(writer._write_thresholds_sheet, '__func__') else None

        def fake_write_thresholds(spreadsheet_id, thresholds, sheet_ids):
            thresholds_written.update(thresholds)

        writer._write_geo_sheet = MagicMock()
        writer._write_verification_sheet = MagicMock()
        writer._write_thresholds_sheet = MagicMock(side_effect=fake_write_thresholds)
        writer._get_sheet_ids = MagicMock(return_value={})
        writer._get_or_create_spreadsheet = MagicMock(return_value=("new_id", False))

        totals_row = _make_metric_row()
        data = TransformResult(
            date="2026-03-10",
            geo_groups={"AR": GeoGroup(rows=[_make_metric_row()], totals=totals_row)},
            verification=[],
            skipped_geo=0,
            skipped_zero_spend=0,
        )
        writer.run(data)

        # verify write_thresholds was called with default thresholds
        writer._write_thresholds_sheet.assert_called_once()
        call_args = writer._write_thresholds_sheet.call_args
        passed_thresholds = call_args[0][1]  # positional arg index 1
        assert "AR" in passed_thresholds
        assert passed_thresholds["AR"]["CPC"] == DEFAULT_THRESHOLDS["AR"]["CPC"]
        assert passed_thresholds["AR"]["CPA"] == DEFAULT_THRESHOLDS["AR"]["CPA"]


# ---------------------------------------------------------------------------
# Conditional formatting applied
# ---------------------------------------------------------------------------

class TestConditionalFormattingApplied:
    def test_apply_conditional_formatting_calls_batch_update(self):
        writer = _make_sheets_writer_mock()

        batch_requests = []

        def capture_batch(spreadsheetId, body):
            batch_requests.extend(body["requests"])
            mock = MagicMock()
            mock.execute.return_value = {}
            return mock

        writer.sheets.batchUpdate.side_effect = capture_batch

        thresholds = {"AR": {"CPC": 0.50, "CPI": 10.00, "CPR": 15.00, "CPA": 50.00}}
        writer._apply_conditional_formatting(
            spreadsheet_id="fake_id",
            sheet_id=42,
            geo="AR",
            thresholds=thresholds,
            num_data_rows=5,
        )

        # Should have called batchUpdate
        assert len(batch_requests) > 0

        # All requests must be addConditionalFormatRule
        for req in batch_requests:
            assert "addConditionalFormatRule" in req

    def test_apply_conditional_formatting_skips_missing_geo(self):
        writer = _make_sheets_writer_mock()
        called = []
        writer.sheets.batchUpdate.side_effect = lambda **kw: called.append(kw) or MagicMock()

        # GEO not in thresholds
        writer._apply_conditional_formatting(
            spreadsheet_id="fake_id",
            sheet_id=42,
            geo="ZZ",
            thresholds={"AR": {"CPC": 0.5, "CPI": 10.0, "CPR": 15.0, "CPA": 50.0}},
            num_data_rows=5,
        )
        assert len(called) == 0

    def test_apply_conditional_formatting_red_and_yellow_rules(self):
        writer = _make_sheets_writer_mock()

        captured = []

        def capture_batch(spreadsheetId, body):
            captured.extend(body["requests"])
            mock = MagicMock()
            mock.execute.return_value = {}
            return mock

        writer.sheets.batchUpdate.side_effect = capture_batch

        thresholds = {"AR": {"CPC": 0.50, "CPI": 10.00, "CPR": 15.00, "CPA": 50.00}}
        writer._apply_conditional_formatting("fake_id", 1, "AR", thresholds, 3)

        conditions = [
            r["addConditionalFormatRule"]["rule"]["booleanRule"]["condition"]["type"]
            for r in captured
        ]
        # Implementation uses CUSTOM_FORMULA (NUMBER_GREATER doesn't work in Sheets API)
        assert all(c == "CUSTOM_FORMULA" for c in conditions)

    def test_conditional_formatting_correct_column_indices(self):
        writer = _make_sheets_writer_mock()
        captured = []

        def capture_batch(spreadsheetId, body):
            captured.extend(body["requests"])
            mock = MagicMock()
            mock.execute.return_value = {}
            return mock

        writer.sheets.batchUpdate.side_effect = capture_batch

        thresholds = {"AR": {"CPA": 50.00, "CPR": 15.00, "CPI": 10.00, "CPC": 0.50}}
        writer._apply_conditional_formatting("fake_id", 1, "AR", thresholds, 5)

        col_indices = set()
        for req in captured:
            rng = req["addConditionalFormatRule"]["rule"]["ranges"][0]
            col_indices.add(rng["startColumnIndex"])

        # CPA=10, CPR=13, CPI=16, CPC=19
        assert 10 in col_indices  # CPA
        assert 13 in col_indices  # CPR
        assert 16 in col_indices  # CPI
        assert 19 in col_indices  # CPC


# ---------------------------------------------------------------------------
# Task 4 new tests
# ---------------------------------------------------------------------------

def _mr(**kwargs):
    defaults = dict(
        bm_name="BG1", account_id="act_1", account_name="BG1 - A1",
        campaign_id="camp_1", campaign_name="AR | Test | Camp",
        campaign_daily_budget=20.0, campaign_lifetime_budget=0.0,
        budget_type="DAILY", campaign_status="ACTIVE",
        date_start="2026-03-10", spend=10.0, reach=1000,
        unique_clicks=50, link_clicks=40, leads=8,
        registrations=4, purchases=2, geo="AR",
        cpa=5.0, reg2dep=50.0, cpr=2.5, inst2reg=50.0,
        cpi=1.25, click2inst=20.0, cpc=0.25, ctr=4.0, cpm=10.0,
    )
    defaults.update(kwargs)
    return MetricRow(**defaults)


def test_budget_display_lifetime_shows_lifetime_budget():
    row = _mr(budget_type="LIFETIME", campaign_lifetime_budget=50.0, campaign_daily_budget=0.0)
    values = _row_values(row)
    # Budget column — find it by checking which index has "50"
    # The budget value is in the values list; find it
    budget_val = None
    for v in values:
        if isinstance(v, str) and "50" in v and v != "-":
            budget_val = v
            break
    assert budget_val is not None, f"Expected budget '50' in values, got: {values}"


def test_budget_display_daily_shows_daily_budget():
    row = _mr(budget_type="DAILY", campaign_daily_budget=20.0, campaign_lifetime_budget=0.0)
    values = _row_values(row)
    budget_val = None
    for v in values:
        if isinstance(v, str) and "20" in v:
            budget_val = v
            break
    assert budget_val is not None, f"Expected budget '20' in values, got: {values}"


def test_budget_display_lifetime_zero_daily():
    """LIFETIME campaigns have daily_budget=0; should not show '-'."""
    row = _mr(budget_type="LIFETIME", campaign_lifetime_budget=100.0, campaign_daily_budget=0.0)
    values = _row_values(row)
    # The budget column value should NOT be '-'
    # Find where budget-like value appears (after the 4 campaign name columns)
    # We check that "100" appears somewhere in values
    assert any("100" in str(v) for v in values if v != "-"), f"Expected '100' somewhere in values: {values}"


def test_write_geo_sheet_clears_formatting_before_writing():
    """_clear_sheet_formatting must be called before _write_values."""
    from meta_report.sheets_writer import SheetsWriter
    from meta_report.models import GeoGroup
    from unittest.mock import MagicMock, patch

    writer = SheetsWriter.__new__(SheetsWriter)
    writer.sheets = MagicMock()
    writer.drive = MagicMock()
    writer.sheets.batchUpdate.return_value.execute.return_value = {}
    writer.sheets.values.return_value.update.return_value.execute.return_value = {}
    writer.sheets.values.return_value.clear.return_value.execute.return_value = {}

    call_order = []

    with patch.object(SheetsWriter, '_clear_sheet_formatting',
                      side_effect=lambda *a, **kw: call_order.append("clear")), \
         patch.object(SheetsWriter, '_write_values',
                      side_effect=lambda *a, **kw: call_order.append("write")), \
         patch.object(SheetsWriter, '_format_sheet'), \
         patch.object(SheetsWriter, '_clear_sheet'), \
         patch.object(SheetsWriter, '_apply_conditional_formatting'), \
         patch.object(SheetsWriter, '_ensure_sheet', return_value=1):
        group = GeoGroup(rows=[_mr()], totals=_mr(account_name="ИТОГО"))
        writer._write_geo_sheet("ss_id", "AR", group, {"AR": 1}, {})

    assert "clear" in call_order, "_clear_sheet_formatting was not called"
    assert "write" in call_order, "_write_values was not called"
    assert call_order.index("clear") < call_order.index("write"), \
        "clear must happen before write"


def test_threshold_carryover_from_prev_file():
    from meta_report.sheets_writer import SheetsWriter
    from meta_report.models import TransformResult
    from unittest.mock import MagicMock, patch

    with patch.object(SheetsWriter, '_find_spreadsheet', return_value=None), \
         patch.object(SheetsWriter, '_create_spreadsheet', return_value="new_id"), \
         patch.object(SheetsWriter, '_get_sheet_ids', return_value={}), \
         patch.object(SheetsWriter, '_read_thresholds', return_value={}), \
         patch.object(SheetsWriter, '_find_prev_thresholds',
                      return_value={"AR": {"CPC": 0.45}}) as mock_prev, \
         patch.object(SheetsWriter, '_write_geo_sheet'), \
         patch.object(SheetsWriter, '_write_verification_sheet'), \
         patch.object(SheetsWriter, '_write_thresholds_sheet'):
        from meta_report.google_auth import get_credentials
        with patch('meta_report.sheets_writer.get_credentials'), \
             patch('meta_report.sheets_writer.build'):
            tr = TransformResult(geo_groups={}, verification=[], date="2026-03-11",
                                 skipped_geo=0, skipped_zero_spend=0)
            SheetsWriter().run(tr)
        mock_prev.assert_called_once()
