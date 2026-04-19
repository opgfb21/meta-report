import os, tempfile, importlib
from unittest.mock import patch

def test_load_returns_defaults_when_no_file():
    with tempfile.TemporaryDirectory() as tmpdir:
        state_file = os.path.join(tmpdir, "state.json")
        with patch("meta_report.bot_state.STATE_FILE", state_file):
            import meta_report.bot_state as bs
            importlib.reload(bs)
            params = bs.load_params()
    assert params.level == "ad"
    assert params.period == "last_7d"
    assert params.geo == "all"

def test_save_and_load_roundtrip():
    with tempfile.TemporaryDirectory() as tmpdir:
        state_file = os.path.join(tmpdir, "state.json")
        with patch("meta_report.bot_state.STATE_FILE", state_file):
            import meta_report.bot_state as bs
            importlib.reload(bs)
            from meta_report.models import CustomReportParams
            p = CustomReportParams(level="campaign", period="yesterday", geo="AR,PE")
            bs.save_params(p)
            loaded = bs.load_params()
    assert loaded.level == "campaign"
    assert loaded.period == "yesterday"
    assert loaded.geo == "AR,PE"

def test_save_is_atomic():
    with tempfile.TemporaryDirectory() as tmpdir:
        state_file = os.path.join(tmpdir, "state.json")
        with patch("meta_report.bot_state.STATE_FILE", state_file):
            import meta_report.bot_state as bs
            importlib.reload(bs)
            from meta_report.models import CustomReportParams
            bs.save_params(CustomReportParams())
            assert os.path.exists(state_file)
            assert not os.path.exists(state_file + ".tmp")

def test_validate_geo_codes():
    from meta_report.bot_state import validate_geo
    assert validate_geo("all") == (True, "all")
    assert validate_geo("AR") == (True, "AR")
    ok, val = validate_geo("AR, PE, CL")
    assert ok
    assert val == "AR,PE,CL"
    assert validate_geo("")[0] is False
    assert validate_geo("ARGEN")[0] is False
    assert validate_geo("ar")[0] is False    # must be uppercase

def test_validate_custom_dates():
    from meta_report.bot_state import validate_custom_dates
    ok, start, end = validate_custom_dates("01-03-2026 07-03-2026")
    assert ok and start == "01-03-2026" and end == "07-03-2026"
    assert validate_custom_dates("07-03-2026 01-03-2026")[0] is False   # end before start
    assert validate_custom_dates("01-03-2026 01-03-2026")[0] is False   # equal = invalid
    assert validate_custom_dates("2026-03-01 2026-03-07")[0] is False   # wrong format
    assert validate_custom_dates("garbage")[0] is False
