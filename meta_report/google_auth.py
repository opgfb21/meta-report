import os
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from google.oauth2.credentials import Credentials
from google.oauth2 import service_account
from google.auth.transport.requests import Request

SCOPES = [
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/contacts",
    "https://mail.google.com/",
]

_SA_DEFAULT = os.path.expanduser("~/.claude/.google/service_account.json")


def _parse_token_file(token_path: str) -> dict:
    """Parse token.json — supports both plain JSON and YAML-wrapped format."""
    raw = Path(token_path).read_text(encoding="utf-8")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    m = re.search(r"default:\s*'(.+)'", raw, re.DOTALL)
    if m:
        return json.loads(m.group(1))
    raise ValueError(f"Cannot parse token file: {token_path}")


def _load_client_secret(secret_path: str) -> dict:
    data = json.loads(Path(secret_path).read_text())
    return next(iter(data.values()))


def get_credentials(
    token_path: str | None = None,
    secret_path: str | None = None,
    service_account_path: str | None = None,
) -> Credentials:
    """Load Google credentials.

    Priority:
      1. Service account JSON (GOOGLE_SERVICE_ACCOUNT_PATH env or service_account_path arg
         or default ~/.claude/.google/service_account.json)
      2. OAuth2 user credentials (token.json + client_secret.json)
    """
    sa_path = (
        service_account_path
        or os.environ.get("GOOGLE_SERVICE_ACCOUNT_PATH")
        or _SA_DEFAULT
    )

    if Path(sa_path).exists():
        return service_account.Credentials.from_service_account_file(
            sa_path, scopes=SCOPES
        )

    # --- OAuth2 fallback ---
    token_path = token_path or os.path.expanduser(
        os.getenv("GOOGLE_TOKEN_PATH", "~/.claude/.google/token.json")
    )
    secret_path = secret_path or os.path.expanduser(
        os.getenv("GOOGLE_CLIENT_SECRET_PATH", "~/.claude/.google/client_secret.json")
    )

    token_data = _parse_token_file(token_path)
    secret_data = _load_client_secret(secret_path)

    access_token = token_data.get("token") or token_data.get("access_token")
    refresh_token = token_data.get("refresh_token")
    client_id = token_data.get("client_id") or secret_data.get("client_id")
    client_secret = token_data.get("client_secret") or secret_data.get("client_secret")
    token_uri = token_data.get("token_uri") or secret_data.get(
        "token_uri", "https://oauth2.googleapis.com/token"
    )

    expiry = None
    if "expiry" in token_data:
        expiry = datetime.fromisoformat(
            token_data["expiry"].replace("Z", "+00:00")
        ).replace(tzinfo=None)
    elif "expiration_time_millis" in token_data:
        expiry = datetime.utcfromtimestamp(token_data["expiration_time_millis"] / 1000)

    token_scopes = token_data.get("scopes") or token_data.get("scope")
    if isinstance(token_scopes, str):
        token_scopes = token_scopes.split()

    creds = Credentials(
        token=access_token,
        refresh_token=refresh_token,
        client_id=client_id,
        client_secret=client_secret,
        token_uri=token_uri,
        scopes=token_scopes or SCOPES,
        expiry=expiry,
    )

    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        Path(token_path).write_text(creds.to_json())

    return creds
