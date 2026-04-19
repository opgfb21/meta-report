#!/usr/bin/env python3
"""Re-authorize Google OAuth. Works over SSH — no local browser needed.

Usage:
    cd META_Report_v1.1
    source .venv/bin/activate
    python reauth_google.py

It prints a URL. Open it in any browser, authorize, then paste the code back.
"""
import os
from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/contacts",
    "https://mail.google.com/",
]

TOKEN_PATH = os.path.expanduser("~/.claude/.google/token.json")
SECRET_PATH = os.path.expanduser("~/.claude/.google/client_secret.json")


def main():
    if not Path(SECRET_PATH).exists():
        print(f"ERROR: client_secret.json not found at {SECRET_PATH}")
        return

    print("=== Google OAuth Re-authorization ===\n")

    flow = InstalledAppFlow.from_client_secrets_file(
        SECRET_PATH,
        SCOPES,
        redirect_uri="urn:ietf:wg:oauth:2.0:oob",
    )

    auth_url, _ = flow.authorization_url(prompt="consent")
    print("1. Open this URL in your browser:\n")
    print(f"   {auth_url}\n")
    print("2. Authorize access, then copy the code Google shows you.")
    code = input("\nPaste the code here: ").strip()

    flow.fetch_token(code=code)
    creds = flow.credentials

    Path(TOKEN_PATH).write_text(creds.to_json())
    print(f"\n✅ Token saved to {TOKEN_PATH}")
    print("Restart the bot now.")


if __name__ == "__main__":
    main()
