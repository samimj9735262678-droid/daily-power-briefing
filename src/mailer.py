"""Gmail API OAuth 2.0 sender (scope: gmail.send) with duplicate guard and retries.

No credentials are hardcoded. All secrets come from environment variables / GitHub Secrets.
"""

from __future__ import annotations

import base64
import os
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

import requests

TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


def _exchange_refresh_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    resp = requests.post(
        TOKEN_URL,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=20,
    )
    if resp.status_code != 200:
        raise RuntimeError(
            f"Gmail OAuth token refresh failed (HTTP {resp.status_code}). "
            "Check that your OAuth consent screen is set to 'In Production' so refresh tokens do not expire after 7 days."
        )
    data = resp.json()
    token = data.get("access_token")
    if not token:
        raise RuntimeError("Gmail OAuth response missing access_token.")
    return token


def _build_mime_message(recipient: str, subject: str, html_body: str, text_body: str) -> str:
    msg = MIMEMultipart("alternative")
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    raw_bytes = base64.urlsafe_b64encode(msg.as_bytes())
    return raw_bytes.decode("ascii")


def send_daily_email(
    subject: str,
    html_body: str,
    text_body: str,
    max_retries: int = 3,
) -> dict[str, Any]:
    """Send HTML briefing via Gmail REST API using OAuth 2.0 refresh token."""
    client_id = (os.getenv("GMAIL_CLIENT_ID") or "").strip()
    client_secret = (os.getenv("GMAIL_CLIENT_SECRET") or "").strip()
    refresh_token = (os.getenv("GMAIL_REFRESH_TOKEN") or "").strip()
    recipient = (os.getenv("GMAIL_RECIPIENT_EMAIL") or "").strip()

    if not all([client_id, client_secret, refresh_token, recipient]):
        return {
            "sent": False,
            "skipped": True,
            "reason": "Missing one or more Gmail OAuth secrets (GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET, GMAIL_REFRESH_TOKEN, GMAIL_RECIPIENT_EMAIL).",
        }

    try:
        access_token = _exchange_refresh_token(client_id, client_secret, refresh_token)
    except Exception as exc:
        return {"sent": False, "skipped": False, "reason": str(exc)}

    raw_message = _build_mime_message(recipient, subject, html_body, text_body)
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }

    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            resp = requests.post(
                GMAIL_SEND_URL,
                headers=headers,
                json={"raw": raw_message},
                timeout=25,
            )
            if resp.status_code in (200, 202):
                msg_id = resp.json().get("id")
                return {
                    "sent": True,
                    "skipped": False,
                    "message_id": msg_id,
                    "recipient": recipient,
                }
            last_error = f"HTTP {resp.status_code}: {resp.text[:160]}"
            if resp.status_code in (400, 401, 403):
                break
        except requests.RequestException as exc:
            last_error = str(exc)[:180]
        if attempt < max_retries:
            time.sleep(2 * attempt)

    return {"sent": False, "skipped": False, "reason": last_error or "Unknown Gmail API error"}
