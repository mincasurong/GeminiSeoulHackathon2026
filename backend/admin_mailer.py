"""Real admin email notification & central M9G subscription relay for GeminiSpace (SPATIAL_OS).

Delivery priority (sub-second M9G Central Relay + optional direct SMTP/API):
  0. Fast relay to https://budget.mincasurong.com/api/subscriptions/notify
  1. Mailgun HTTPS API (MAILGUN_API_KEY -> https://api.mailgun.net/v3/mincasurong.com/messages)
  2. Resend HTTPS API (RESEND_API_KEY -> https://api.resend.com/emails)
  3. SMTP (SMTP_HOST, SMTP_USER, SMTP_PASS, SMTP_PORT)
  4. If central relay succeeded: { sent: True, provider: "m9g_central_relay", centralRelaySent: True }
  5. Honest fallback: { sent: False, provider: "mailto_fallback", mailtoUrl }
"""

import base64
import html
import json
import logging
import os
import smtplib
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Any, Dict, Optional

logger = logging.getLogger("spatial_os_backend.admin_mailer")

DEFAULT_ADMIN_NOTIFY_EMAIL = "info@mincasurong.com"
DEFAULT_FROM_ADDRESS = "M9G Billing <noreply@mincasurong.com>"
DEFAULT_CENTRAL_RELAY_URL = "https://budget.mincasurong.com/api/subscriptions/notify"
DEFAULT_APP_ID = "geminispace-app"
DEFAULT_APP_URL = "https://geminispace.mincasurong.com"


def build_mailto_url(to: str, subject: str, text_body: str) -> str:
    return (
        f"mailto:{to}"
        f"?subject={urllib.parse.quote(subject, safe='')}"
        f"&body={urllib.parse.quote(text_body, safe='')}"
    )


def _build_default_html_body(
    *,
    app_id: str,
    app_url: str,
    notification_type: str,
    subject: str,
    text_body: str,
    metadata: Optional[Dict[str, Any]] = None,
) -> str:
    rows = []
    for k, v in (metadata or {}).items():
        if v is None or str(v).strip() == "":
            continue
        rows.append(
            "<tr>"
            f'<td style="padding:6px 10px;border:1px solid #e4e4e7;font-weight:600;background:#fafafa;">{html.escape(str(k))}</td>'
            f'<td style="padding:6px 10px;border:1px solid #e4e4e7;font-family:monospace;">{html.escape(str(v))}</td>'
            "</tr>"
        )
    table_html = (
        f'<table style="border-collapse:collapse;width:100%;margin-top:14px;font-size:13px;">{"".join(rows)}</table>'
        if rows
        else ""
    )
    return "\n".join(
        [
            '<div style="font-family:system-ui,-apple-system,sans-serif;color:#18181b;max-width:640px;line-height:1.5;">',
            f'<h2 style="margin:0 0 8px;color:#059669;">{html.escape(subject)}</h2>',
            (
                f'<p style="margin:0 0 12px;font-size:13px;color:#52525b;">'
                f"App: <strong>{html.escape(app_id)}</strong> &middot; "
                f'<a href="{html.escape(app_url)}">{html.escape(app_url)}</a> &middot; '
                f"Type: {html.escape(notification_type)}</p>"
            ),
            f'<pre style="background:#f4f4f5;padding:12px;border-radius:8px;white-space:pre-wrap;font-size:13px;">{html.escape(text_body)}</pre>',
            table_html,
            "</div>",
        ]
    )


def _mirror_to_central_relay(
    *,
    app_id: str,
    app_url: str,
    notification_type: str,
    to_email: str,
    subject: str,
    text_body: str,
    reply_to: Optional[str],
    metadata: Optional[Dict[str, Any]],
) -> bool:
    relay_url = (os.environ.get("M9G_SUBSCRIPTIONS_RELAY_URL") or DEFAULT_CENTRAL_RELAY_URL).strip()
    if not relay_url:
        return False
    payload = {
        "appId": app_id,
        "appUrl": app_url,
        "type": notification_type,
        "to": to_email,
        "subject": subject,
        "textBody": text_body,
        "replyTo": (reply_to or "").strip(),
        "metadata": metadata or {},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    req = urllib.request.Request(
        relay_url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-M9G-App": app_id,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return 200 <= resp.status < 300
    except Exception as err:
        logger.warning(f"[admin_mailer] Central relay warning: {err}")
        return False


def _send_via_mailgun(
    *,
    api_key: str,
    domain: str,
    from_address: str,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
    reply_to: Optional[str],
) -> tuple[bool, Optional[str]]:
    form: Dict[str, str] = {
        "from": from_address,
        "to": to_email,
        "subject": subject,
        "text": text_body,
        "html": html_body,
    }
    if reply_to and "@" in reply_to:
        form["h:Reply-To"] = reply_to.strip()

    auth = base64.b64encode(f"api:{api_key}".encode("utf-8")).decode("ascii")
    url = f"https://api.mailgun.net/v3/{urllib.parse.quote(domain, safe='')}/messages"
    req = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(form).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=7.0) as resp:
            if 200 <= resp.status < 300:
                return True, None
            return False, f"Mailgun HTTP {resp.status}"
    except urllib.error.HTTPError as err:
        body = ""
        try:
            body = err.read().decode("utf-8", errors="ignore")[:200]
        except Exception:
            pass
        logger.warning(f"[admin_mailer] Mailgun HTTP {err.code}: {body}")
        return False, f"Mailgun HTTP {err.code}"
    except Exception as err:
        logger.warning(f"[admin_mailer] Mailgun error: {err}")
        return False, str(err)


def _send_via_resend(
    *,
    api_key: str,
    from_address: str,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
    reply_to: Optional[str],
) -> tuple[bool, Optional[str]]:
    payload: Dict[str, Any] = {
        "from": from_address,
        "to": [to_email],
        "subject": subject,
        "text": text_body,
        "html": html_body,
    }
    if reply_to and "@" in reply_to:
        payload["reply_to"] = reply_to.strip()

    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=7.0) as resp:
            if 200 <= resp.status < 300:
                return True, None
            return False, f"Resend HTTP {resp.status}"
    except urllib.error.HTTPError as err:
        logger.warning(f"[admin_mailer] Resend HTTP {err.code}")
        return False, f"Resend HTTP {err.code}"
    except Exception as err:
        logger.warning(f"[admin_mailer] Resend error: {err}")
        return False, str(err)


def _send_via_smtp(
    *,
    host: str,
    port: int,
    user: str,
    password: str,
    from_address: str,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
    reply_to: Optional[str],
) -> tuple[bool, Optional[str]]:
    msg = EmailMessage()
    msg["From"] = from_address
    msg["To"] = to_email
    msg["Subject"] = subject
    if reply_to and "@" in reply_to:
        msg["Reply-To"] = reply_to.strip()
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=7.0) as smtp:
                smtp.login(user, password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=7.0) as smtp:
                smtp.ehlo()
                smtp.starttls()
                smtp.login(user, password)
                smtp.send_message(msg)
        return True, None
    except Exception as err:
        logger.warning(f"[admin_mailer] SMTP error: {err}")
        return False, str(err)


def send_admin_notification(
    *,
    notification_type: str,
    subject: str,
    text_body: str,
    reply_to: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    html_body: Optional[str] = None,
    app_id: str = DEFAULT_APP_ID,
    app_url: str = DEFAULT_APP_URL,
) -> Dict[str, Any]:
    """Deliver a real admin notification to info@mincasurong.com and mirror to budget.mincasurong.com."""
    to_email = (os.environ.get("ADMIN_NOTIFY_EMAIL") or DEFAULT_ADMIN_NOTIFY_EMAIL).strip()
    from_address = (os.environ.get("ADMIN_NOTIFY_FROM") or DEFAULT_FROM_ADDRESS).strip()
    resolved_html = html_body or _build_default_html_body(
        app_id=app_id,
        app_url=app_url,
        notification_type=notification_type,
        subject=subject,
        text_body=text_body,
        metadata=metadata,
    )
    mailto_url = build_mailto_url(to_email, subject, text_body)

    if os.environ.get("ADMIN_MAILER_DISABLE_NETWORK", "").strip().lower() in ("1", "true", "yes"):
        return {
            "sent": False,
            "provider": "mailto_fallback",
            "to": to_email,
            "requiresActivation": False,
            "centralRelaySent": False,
            "mailtoUrl": mailto_url,
            "detail": "Network delivery disabled by ADMIN_MAILER_DISABLE_NETWORK",
        }

    central_relay_sent = _mirror_to_central_relay(
        app_id=app_id,
        app_url=app_url,
        notification_type=notification_type,
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        reply_to=reply_to,
        metadata=metadata,
    )

    last_detail: Optional[str] = None

    # Priority 1: Mailgun HTTPS API
    mailgun_key = (os.environ.get("MAILGUN_API_KEY") or "").strip()
    if mailgun_key:
        mailgun_domain = (os.environ.get("MAILGUN_DOMAIN") or "mincasurong.com").strip()
        ok, detail = _send_via_mailgun(
            api_key=mailgun_key,
            domain=mailgun_domain,
            from_address=from_address,
            to_email=to_email,
            subject=subject,
            text_body=text_body,
            html_body=resolved_html,
            reply_to=reply_to,
        )
        if ok:
            return {
                "sent": True,
                "provider": "mailgun",
                "to": to_email,
                "requiresActivation": False,
                "centralRelaySent": central_relay_sent,
                "mailtoUrl": mailto_url,
            }
        last_detail = detail

    # Priority 2: Resend HTTPS API
    resend_key = (os.environ.get("RESEND_API_KEY") or "").strip()
    if resend_key:
        ok, detail = _send_via_resend(
            api_key=resend_key,
            from_address=from_address,
            to_email=to_email,
            subject=subject,
            text_body=text_body,
            html_body=resolved_html,
            reply_to=reply_to,
        )
        if ok:
            return {
                "sent": True,
                "provider": "resend",
                "to": to_email,
                "requiresActivation": False,
                "centralRelaySent": central_relay_sent,
                "mailtoUrl": mailto_url,
            }
        last_detail = detail

    # Priority 3: SMTP
    smtp_host = (os.environ.get("SMTP_HOST") or "").strip()
    smtp_user = (os.environ.get("SMTP_USER") or "").strip()
    smtp_pass = (os.environ.get("SMTP_PASS") or "").strip()
    if smtp_host and smtp_user and smtp_pass:
        smtp_port = int(os.environ.get("SMTP_PORT") or "587")
        ok, detail = _send_via_smtp(
            host=smtp_host,
            port=smtp_port,
            user=smtp_user,
            password=smtp_pass,
            from_address=from_address,
            to_email=to_email,
            subject=subject,
            text_body=text_body,
            html_body=resolved_html,
            reply_to=reply_to,
        )
        if ok:
            return {
                "sent": True,
                "provider": "smtp",
                "to": to_email,
                "requiresActivation": False,
                "centralRelaySent": central_relay_sent,
                "mailtoUrl": mailto_url,
            }
        last_detail = detail

    if central_relay_sent:
        return {
            "sent": True,
            "provider": "m9g_central_relay",
            "to": to_email,
            "requiresActivation": False,
            "centralRelaySent": True,
            "mailtoUrl": mailto_url,
            "detail": last_detail,
        }

    return {
        "sent": False,
        "provider": "mailto_fallback",
        "to": to_email,
        "requiresActivation": False,
        "centralRelaySent": False,
        "mailtoUrl": mailto_url,
        "detail": last_detail,
    }
