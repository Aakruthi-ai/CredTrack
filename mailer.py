"""Sends the sign-up verification code by email.

Render's free web services block the normal mail ports (25, 465, 587), so the default route is an HTTPS email API.

  Brevo (free, 300 emails a day, no domain needed):
      BREVO_API_KEY   your Brevo API key (an "xkeysib-..." value)
      MAIL_FROM       a sender address you verified inside Brevo (for example your own Gmail)
      MAIL_FROM_NAME  optional, default "CredTrack"

  Any normal SMTP server (works on hosts that allow SMTP, and on your own computer):
      SMTP_HOST, SMTP_PORT (default 587), SMTP_USER, SMTP_PASSWORD, MAIL_FROM

  Testing without any email account:
      VERIFY_EMAIL_DEV=1   the code is printed in the server log instead of being emailed.

If none of these is set, email verification is switched off and sign-up works as before.
"""
import json
import os
import smtplib
import ssl
import urllib.error
import urllib.request
from email.message import EmailMessage

BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "").strip()
SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587") or 587)
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
MAIL_FROM = os.environ.get("MAIL_FROM", "").strip() or SMTP_USER
MAIL_FROM_NAME = os.environ.get("MAIL_FROM_NAME", "CredTrack").strip() or "CredTrack"
DEV_MODE = os.environ.get("VERIFY_EMAIL_DEV", "").strip().lower() in {"1", "true", "yes"}


def provider() -> str:
    """Which route is in use: 'brevo', 'smtp', 'dev' (code printed in the log) or 'none'."""
    if BREVO_API_KEY and MAIL_FROM:
        return "brevo"
    if SMTP_HOST and MAIL_FROM:
        return "smtp"
    if DEV_MODE:
        return "dev"
    return "none"


def enabled() -> bool:
    return provider() != "none"


def _subject_and_bodies(code: str, name: str, minutes: int):
    hello = f"Hi {name}," if name else "Hi,"
    text = (f"{hello}\n\nYour CredTrack verification code is {code}\n\n"
            f"It works for {minutes} minutes. If you did not create a CredTrack account, ignore this email.\n")
    html = (f"<div style='font-family:Arial,sans-serif;max-width:420px;margin:auto;padding:24px;"
            f"border:1px solid #e2e8f0;border-radius:12px'>"
            f"<p style='margin:0 0 12px'>{hello}</p>"
            f"<p style='margin:0 0 8px'>Your CredTrack verification code is</p>"
            f"<p style='font-size:32px;letter-spacing:8px;font-weight:700;margin:0 0 16px'>{code}</p>"
            f"<p style='color:#64748b;font-size:13px;margin:0'>It works for {minutes} minutes. "
            f"If you did not create a CredTrack account, ignore this email.</p></div>")
    return f"{code} is your CredTrack verification code", text, html


def _send_brevo(to: str, subject: str, text: str, html: str):
    payload = {"sender": {"name": MAIL_FROM_NAME, "email": MAIL_FROM},
               "to": [{"email": to}], "subject": subject, "htmlContent": html, "textContent": text}
    req = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email", data=json.dumps(payload).encode(), method="POST",
        headers={"api-key": BREVO_API_KEY, "content-type": "application/json", "accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            r.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:300]
        raise RuntimeError(f"Brevo refused the email ({e.code}): {detail}")


def _send_smtp(to: str, subject: str, text: str, html: str):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = f"{MAIL_FROM_NAME} <{MAIL_FROM}>", to, subject
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    if SMTP_PORT == 465:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15, context=ssl.create_default_context()) as s:
            if SMTP_USER:
                s.login(SMTP_USER, SMTP_PASSWORD)
            s.send_message(msg)
    else:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as s:
            s.starttls(context=ssl.create_default_context())
            if SMTP_USER:
                s.login(SMTP_USER, SMTP_PASSWORD)
            s.send_message(msg)


def send_code(to: str, code: str, name: str = "", minutes: int = 10):
    """Email the code. Raises RuntimeError with a short reason if it could not be sent."""
    route = provider()
    subject, text, html = _subject_and_bodies(code, name, minutes)
    try:
        if route == "brevo":
            _send_brevo(to, subject, text, html)
        elif route == "smtp":
            _send_smtp(to, subject, text, html)
        elif route == "dev":
            print(f"[credtrack] DEV verification code for {to}: {code}", flush=True)
        else:
            raise RuntimeError("Email is not set up on this server.")
    except RuntimeError:
        raise
    except Exception as e:  # network, timeout, login refused ...
        raise RuntimeError(f"{type(e).__name__}: {e}")
