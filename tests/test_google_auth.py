import json
import pytest
from unittest.mock import patch, Mock, MagicMock
from meta_report.google_auth import get_credentials, SCOPES

def make_token_file(tmp_path, expired=False):
    from datetime import datetime, timezone, timedelta
    if expired:
        expiry = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    else:
        expiry = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    token_data = {
        "token": "ya29.test_token",
        "refresh_token": "1//test_refresh",
        "token_uri": "https://oauth2.googleapis.com/token",
        "client_id": "test.apps.googleusercontent.com",
        "client_secret": "test_secret",
        "scopes": SCOPES,
        "expiry": expiry,
    }
    token_file = tmp_path / "token.json"
    token_file.write_text(json.dumps(token_data))
    return str(token_file)

def test_loads_valid_token(tmp_path):
    token_path = make_token_file(tmp_path, expired=False)
    with patch("meta_report.google_auth.Request"):
        creds = get_credentials(token_path=token_path)
    assert creds is not None
    assert creds.token == "ya29.test_token"

def test_missing_token_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        get_credentials(token_path=str(tmp_path / "nonexistent.json"))
