"""One-time local helper to generate a Gmail OAuth 2.0 refresh token (scope: gmail.send).

Usage:
  1. Download your Desktop App OAuth client JSON from Google Cloud Console.
  2. Run: python scripts/setup_gmail_oauth.py /path/to/client_secret.json
  3. Approve the prompt in your browser (using your Gmail account).
  4. Copy the printed GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET, and GMAIL_REFRESH_TOKEN
     into GitHub Repository Settings -> Secrets and variables -> Actions.

IMPORTANT:
  - In Google Cloud Console -> OAuth Consent Screen, switch Publishing Status from
    "Testing" to "In Production" BEFORE running this script so the refresh token
    does NOT expire after 7 days!
  - Never commit client_secret.json or print outputs to public logs.
"""

from __future__ import annotations

import json
import secrets
import sys
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import requests

SCOPE = "https://www.googleapis.com/auth/gmail.send"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REDIRECT_PORT = 8765
REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}/callback"


class _CallbackHandler(BaseHTTPRequestHandler):
    auth_code: str | None = None
    expected_state: str = ""

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        state = params.get("state", [""])[0]
        if state != self.expected_state:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"Invalid OAuth state.")
            return
        code = params.get("code", [None])[0]
        if code:
            _CallbackHandler.auth_code = code
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h3>Gmail OAuth complete! You may close this tab and return to your terminal.</h3>")
        else:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"Authorization code missing.")

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python scripts/setup_gmail_oauth.py /path/to/client_secret.json")
        return 1

    secret_path = Path(sys.argv[1])
    raw = json.loads(secret_path.read_text(encoding="utf-8"))
    cfg = raw.get("installed") or raw.get("web")
    if not cfg:
        print("Error: unrecognized OAuth client JSON format.")
        return 1

    client_id = cfg["client_id"]
    client_secret = cfg["client_secret"]
    state = secrets.token_urlsafe(16)
    _CallbackHandler.expected_state = state

    query = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": REDIRECT_URI,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    )
    url = f"{AUTH_URL}?{query}"
    print("Opening browser for Gmail OAuth (gmail.send scope only)...")
    print(f"If it does not open automatically, visit:\n{url}\n")
    webbrowser.open(url)

    server = HTTPServer(("127.0.0.1", REDIRECT_PORT), _CallbackHandler)
    server.handle_request()
    server.server_close()

    if not _CallbackHandler.auth_code:
        print("Error: did not receive authorization code.")
        return 1

    resp = requests.post(
        TOKEN_URL,
        data={
            "code": _CallbackHandler.auth_code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        },
        timeout=20,
    )
    if resp.status_code != 200:
        print(f"Token exchange failed (HTTP {resp.status_code}): {resp.text}")
        return 1

    tokens = resp.json()
    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        print("Warning: no refresh_token returned. Revoke app access in Google Account and re-run with prompt=consent.")
        return 1

    print("\n=== Store these in GitHub Repository Secrets (DO NOT COMMIT) ===")
    print(f"GMAIL_CLIENT_ID={client_id}")
    print(f"GMAIL_CLIENT_SECRET={client_secret}")
    print(f"GMAIL_REFRESH_TOKEN={refresh_token}")
    print("GMAIL_RECIPIENT_EMAIL=your_email@gmail.com")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
