import json
import urllib.request
from fastapi.testclient import TestClient

import admin_mailer
import main
from main import app
from storage import issue_session_token


class _FakeHttpResp:
    def __init__(self, body: dict, status: int = 200):
        self._raw = json.dumps(body).encode("utf-8")
        self.status = status

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_mailgun_delivery_and_central_relay_mirror(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout=5.0):
        calls.append((req.full_url, req.get_method(), dict(req.header_items())))
        return _FakeHttpResp({"id": "mg_123", "message": "Queued"}, 200)

    monkeypatch.delenv("ADMIN_MAILER_DISABLE_NETWORK", raising=False)
    monkeypatch.setenv("MAILGUN_API_KEY", "key-test-mailgun")
    monkeypatch.setenv("MAILGUN_DOMAIN", "mincasurong.com")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.setattr(admin_mailer.urllib.request, "urlopen", fake_urlopen)

    res = admin_mailer.send_admin_notification(
        notification_type="SUBSCRIPTION_ORDER",
        subject="[GeminiSpace] Test Order",
        text_body="Order test body",
        reply_to="buyer@company.com",
        metadata={"order_id": "ord_1"},
    )
    assert res["sent"] is True
    assert res["provider"] == "mailgun"
    assert res["to"] == "info@mincasurong.com"
    assert res["centralRelaySent"] is True
    assert res["mailtoUrl"].startswith("mailto:info@mincasurong.com?")

    urls = [c[0] for c in calls]
    assert "https://budget.mincasurong.com/api/subscriptions/notify" in urls
    assert "https://api.mailgun.net/v3/mincasurong.com/messages" in urls


def test_resend_fallback_when_mailgun_unset(monkeypatch):
    urls = []

    def fake_urlopen(req, timeout=5.0):
        urls.append(req.full_url)
        return _FakeHttpResp({"id": "re_123"}, 200)

    monkeypatch.delenv("ADMIN_MAILER_DISABLE_NETWORK", raising=False)
    monkeypatch.delenv("MAILGUN_API_KEY", raising=False)
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.setattr(admin_mailer.urllib.request, "urlopen", fake_urlopen)

    res = admin_mailer.send_admin_notification(
        notification_type="B2B_INQUIRY",
        subject="[GeminiSpace] Resend Inquiry",
        text_body="Hello enterprise",
    )
    assert res["sent"] is True
    assert res["provider"] == "resend"
    assert "https://api.resend.com/emails" in urls


def test_smtp_fallback_when_api_keys_unset(monkeypatch):
    smtp_sent = []

    class _FakeSmtp:
        def __init__(self, host, port, timeout=7.0):
            self.host = host
            self.port = port

        def ehlo(self):
            pass

        def starttls(self):
            pass

        def login(self, user, password):
            smtp_sent.append(("login", user))

        def send_message(self, msg):
            smtp_sent.append(("send", msg["To"], msg["Subject"]))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.delenv("ADMIN_MAILER_DISABLE_NETWORK", raising=False)
    monkeypatch.delenv("MAILGUN_API_KEY", raising=False)
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "mailer@mincasurong.com")
    monkeypatch.setenv("SMTP_PASS", "secret-pass")
    monkeypatch.setattr(admin_mailer.urllib.request, "urlopen", lambda req, timeout=5.0: _FakeHttpResp({"ok": True}, 200))
    monkeypatch.setattr(admin_mailer.smtplib, "SMTP", _FakeSmtp)

    res = admin_mailer.send_admin_notification(
        notification_type="B2B_INQUIRY",
        subject="[GeminiSpace] SMTP Test",
        text_body="Body",
    )
    assert res["sent"] is True
    assert res["provider"] == "smtp"
    assert ("send", "info@mincasurong.com", "[GeminiSpace] SMTP Test") in smtp_sent


def test_central_relay_counts_as_sent_without_direct_mail_keys(monkeypatch):
    captured = []

    def fake_urlopen(req, timeout=5.0):
        payload = json.loads(req.data.decode("utf-8")) if req.data else {}
        captured.append((req.full_url, payload, timeout))
        return _FakeHttpResp({"ok": True}, 200)

    monkeypatch.delenv("ADMIN_MAILER_DISABLE_NETWORK", raising=False)
    monkeypatch.delenv("MAILGUN_API_KEY", raising=False)
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.setattr(admin_mailer.urllib.request, "urlopen", fake_urlopen)

    res = admin_mailer.send_admin_notification(
        notification_type="SUBSCRIPTION_ORDER",
        subject="Pro Subscription Order",
        text_body="Upgrade requested",
        reply_to="customer@example.org",
        metadata={"order_id": "ord_relay1"},
    )
    assert res["sent"] is True
    assert res["provider"] == "m9g_central_relay"
    assert res["centralRelaySent"] is True
    assert res["to"] == "info@mincasurong.com"
    assert len(captured) == 1
    assert captured[0][0] == "https://budget.mincasurong.com/api/subscriptions/notify"
    assert captured[0][1]["appId"] == "geminispace-app"
    assert captured[0][1]["appUrl"] == "https://geminispace.mincasurong.com"
    assert captured[0][1]["replyTo"] == "customer@example.org"


def test_honest_mailto_fallback_when_all_transports_fail(monkeypatch):
    def fail_urlopen(req, timeout=5.0):
        raise OSError("network unreachable")

    monkeypatch.delenv("ADMIN_MAILER_DISABLE_NETWORK", raising=False)
    monkeypatch.delenv("MAILGUN_API_KEY", raising=False)
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.setattr(admin_mailer.urllib.request, "urlopen", fail_urlopen)

    res = admin_mailer.send_admin_notification(
        notification_type="SUBSCRIPTION_ORDER",
        subject="[GeminiSpace] Fallback Test",
        text_body="Please approve",
    )
    assert res["sent"] is False
    assert res["provider"] == "mailto_fallback"
    assert res["centralRelaySent"] is False
    assert res["mailtoUrl"].startswith("mailto:info@mincasurong.com?subject=")


def test_create_order_checkout_and_b2b_inquiry_endpoints(monkeypatch):
    sent_events = []

    def fake_send(**kwargs):
        sent_events.append(kwargs)
        return {
            "sent": False,
            "provider": "mailto_fallback",
            "to": "info@mincasurong.com",
            "requiresActivation": False,
            "centralRelaySent": True,
            "mailtoUrl": admin_mailer.build_mailto_url(
                "info@mincasurong.com", kwargs["subject"], kwargs["text_body"]
            ),
            "detail": "fallback in test",
        }

    monkeypatch.setattr(main, "send_admin_notification", fake_send)
    client = TestClient(app)

    # 1. Unauthenticated create-order -> 401
    unauth = client.post(
        "/api/billing/create-order",
        json={"workspace_id": "order_ws", "user_email": "buyer@corp.io", "tier": "pro"},
    )
    assert unauth.status_code == 401

    # 2. Authenticated non-admin create-order -> 200 pending_approval (tier stays free!)
    user_token = issue_session_token("buyer@corp.io", is_admin=False)
    order_res = client.post(
        "/api/billing/create-order",
        headers={"Authorization": f"Bearer {user_token}"},
        json={
            "workspace_id": "order_ws",
            "user_email": "buyer@corp.io",
            "user_name": "Buyer",
            "tier": "pro",
            "billing_cycle": "annual",
            "payment_method": "stripe",
            "organization_name": "Robotics Corp",
        },
    )
    assert order_res.status_code == 200
    odata = order_res.json()
    assert odata["status"] == "pending_approval"
    assert odata["receipt"]["status"] == "pending"
    assert odata["workspace"]["tier"] == "free"
    assert odata["emailDelivery"]["sent"] is False
    assert odata["emailDelivery"]["provider"] == "mailto_fallback"
    assert odata["emailDelivery"]["mailtoUrl"].startswith("mailto:info@mincasurong.com?")

    # 3. B2B inquiry validation & delivery
    bad_b2b = client.post(
        "/api/b2b/inquiry",
        json={"name": "Alex", "email": "not-an-email", "organization": "Lab", "message": "Hi"},
    )
    assert bad_b2b.status_code == 400

    b2b_res = client.post(
        "/api/b2b/inquiry",
        json={
            "name": "Alex Kim",
            "email": "alex@robotics.co",
            "organization": "Spatial Robotics Co",
            "team_size": "10-50",
            "message": "Need ROS2 Nav2 multi-room mapping deployment.",
        },
    )
    assert b2b_res.status_code == 200
    bdata = b2b_res.json()
    assert bdata["status"] == "received"
    assert bdata["inquiry_id"].startswith("b2b_")
    assert bdata["emailDelivery"]["mailtoUrl"].startswith("mailto:info@mincasurong.com?")
    assert len(sent_events) == 2
