import json
import pytest
from meta_report.config import load_bm_tokens

def test_load_bm_tokens(tmp_path):
    tokens_file = tmp_path / "meta_tokens.json"
    tokens_file.write_text(json.dumps({
        "business_managers": [
            {"name": "BG5", "token": "tok1"},
            {"name": "BG6", "token": "tok2"}
        ]
    }))
    bms = load_bm_tokens(str(tokens_file))
    assert len(bms) == 2
    assert bms[0]["name"] == "BG5"
    assert bms[0]["token"] == "tok1"

def test_curly_quote_fix(tmp_path):
    tokens_file = tmp_path / "meta_tokens.json"
    # Write bytes with typographic curly quotes around BG5
    tokens_file.write_bytes(
        b'{"business_managers": [{"name": "\xe2\x80\x9cBG5\xe2\x80\x9d", "token": "tok"}]}'
    )
    bms = load_bm_tokens(str(tokens_file))
    assert '"BG5"' == bms[0]["name"]

def test_missing_file_raises():
    with pytest.raises(FileNotFoundError):
        load_bm_tokens("/nonexistent/path.json")
