import io
import uuid
from fastapi import HTTPException
from fastapi.testclient import TestClient
import main
from main import app, VLA_RATE_LIMIT_MAX_REQUESTS, _rate_limit_buckets
from storage import (
    issue_session_token,
    verify_session_token,
    is_synthetic_or_guest_email,
    _sync_user_to_firestore,
    _sync_payment_to_firestore,
)
from vla_service import VLAService

client = TestClient(app)


def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "version" in data


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"

    healthz_res = client.get("/healthz")
    assert healthz_res.status_code == 200
    assert healthz_res.json()["status"] == "healthy"

    cfg_res = client.get("/api/config")
    assert cfg_res.status_code == 200
    cfg = cfg_res.json()
    assert cfg["defaultEngine"] == "gemini-2.5-flash"
    assert isinstance(cfg["vertexai"], bool)
    assert cfg["gcpLocation"] == "global"
    assert cfg["thinkingLevel"] == "HIGH"
    assert cfg["monetizationModel"] == "buymeacoffee"
    assert cfg["buyMeACoffeeUrl"] == "https://buymeacoffee.com/mincasurong"
    assert "gcpProjectId" in cfg


def test_engines_endpoint():
    response = client.get("/api/engines")
    assert response.status_code == 200
    data = response.json()
    assert "engines" in data
    ids = [e["id"] for e in data["engines"]]
    assert "gemini-pro" in ids
    assert "gemini-flash" in ids


def test_graph_endpoint_empty():
    response = client.get("/api/graph")
    assert response.status_code == 200
    data = response.json()
    assert "nodes" in data
    assert "edges" in data
    assert isinstance(data["nodes"], list)
    assert len(data["nodes"]) >= 1
    first = data["nodes"][0]
    assert first.get("parametric_svg", "").startswith("data:image/svg+xml;base64,")
    locations = first.get("locations", [])
    assert len(locations) >= 7
    loc_by_id = {loc["object_id"]: loc for loc in locations}
    assert "elevator" in loc_by_id
    assert loc_by_id["elevator"]["ymin"] == 11.5
    assert loc_by_id["elevator"]["xmin"] == 39.8


def test_workspace_and_tier_switching(monkeypatch):
    monkeypatch.setenv("ADMIN_MAILER_DISABLE_NETWORK", "1")
    monkeypatch.setenv("ADMIN_EMAIL", "owner@spatialos.org")
    tenant_id = f"test_tenant_{uuid.uuid4().hex[:8]}"
    res = client.get(f"/api/workspace?workspace_id={tenant_id}")
    assert res.status_code == 200
    ws = res.json()
    assert ws["workspace_id"] == tenant_id
    assert ws["tier"] == "free"

    client.cookies.clear()
    unpaid_res = client.post(
        "/api/workspace/tier",
        json={"workspace_id": tenant_id, "tier": "enterprise", "user_email": "user@example.com"},
    )
    assert unpaid_res.status_code == 402

    spoofed_admin_res = client.post(
        "/api/workspace/tier",
        json={"workspace_id": tenant_id, "tier": "enterprise", "user_email": "owner@spatialos.org"},
    )
    assert spoofed_admin_res.status_code == 401

    admin_token = issue_session_token("owner@spatialos.org", is_admin=True)
    admin_tier_res = client.post(
        "/api/workspace/tier",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"workspace_id": tenant_id, "tier": "enterprise", "user_email": "owner@spatialos.org"},
    )
    assert admin_tier_res.status_code == 200
    updated = admin_tier_res.json()
    assert updated["tier"] == "enterprise"
    assert "gemini-pro" in updated["allowed_engines"]

    unauth_checkout_res = client.post(
        "/api/billing/checkout",
        json={
            "workspace_id": "paid_tenant",
            "user_email": "buyer@example.com",
            "tier": "pro",
            "billing_cycle": "monthly",
            "payment_method": "kakaopay",
        },
    )
    assert unauth_checkout_res.status_code == 401

    buyer_token = issue_session_token("buyer@example.com", is_admin=False)
    non_admin_checkout_res = client.post(
        "/api/billing/checkout",
        headers={"Authorization": f"Bearer {buyer_token}"},
        json={
            "workspace_id": "paid_tenant",
            "user_email": "buyer@example.com",
            "tier": "pro",
            "billing_cycle": "monthly",
            "payment_method": "kakaopay",
        },
    )
    assert non_admin_checkout_res.status_code == 402

    checkout_res = client.post(
        "/api/billing/checkout",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "workspace_id": "paid_tenant",
            "user_email": "buyer@example.com",
            "tier": "pro",
            "billing_cycle": "monthly",
            "payment_method": "kakaopay",
        },
    )
    assert checkout_res.status_code == 200
    checkout_data = checkout_res.json()
    assert checkout_data["status"] == "paid"
    assert checkout_data["workspace"]["tier"] == "pro"
    assert checkout_data["receipt"]["amount_krw"] == 65000

    hist_res = client.get("/api/billing/history?workspace_id=paid_tenant")
    assert hist_res.status_code == 200
    assert hist_res.json()["count"] >= 1

    unauth_cancel_res = client.post(
        "/api/billing/cancel",
        json={
            "workspace_id": "paid_tenant",
            "user_email": "buyer@example.com",
            "order_id": checkout_data["receipt"]["order_id"],
        },
    )
    assert unauth_cancel_res.status_code == 401

    other_token = issue_session_token("intruder@example.com", is_admin=False)
    forbidden_cancel_res = client.post(
        "/api/billing/cancel",
        headers={"Authorization": f"Bearer {other_token}"},
        json={
            "workspace_id": "paid_tenant",
            "user_email": "buyer@example.com",
            "order_id": checkout_data["receipt"]["order_id"],
        },
    )
    assert forbidden_cancel_res.status_code == 403

    cancel_res = client.post(
        "/api/billing/cancel",
        headers={"Authorization": f"Bearer {buyer_token}"},
        json={
            "workspace_id": "paid_tenant",
            "user_email": "buyer@example.com",
            "order_id": checkout_data["receipt"]["order_id"],
        },
    )
    assert cancel_res.status_code == 200
    cancel_data = cancel_res.json()
    assert cancel_data["status"] == "canceled"
    assert cancel_data["workspace"]["tier"] == "free"
    assert cancel_data["workspace"]["subscription_status"] == "free_tier"

    hist_after = client.get("/api/billing/history?workspace_id=paid_tenant").json()
    assert hist_after["payments"][0]["status"] == "canceled"


def test_cad_and_ros2_exports():
    node_name = "Building Elevator Lobby and Stairwell"
    svg_res = client.get(f"/api/node/{node_name}/export?format=svg")
    assert svg_res.status_code == 200
    assert "<svg" in svg_res.text
    assert "CAD BLUEPRINT" in svg_res.text

    dxf_res = client.get(f"/api/node/{node_name}/export?format=dxf")
    assert dxf_res.status_code == 200
    assert "AC1009" in dxf_res.text
    assert "WALLS" in dxf_res.text

    ros_res = client.get(f"/api/node/{node_name}/export?format=ros2")
    assert ros_res.status_code == 200
    ros_data = ros_res.json()
    assert ros_data["action"] == "Nav2_FollowWaypoints"
    assert len(ros_data["waypoints"]) > 0


def test_query_planner_with_waypoints(monkeypatch):
    monkeypatch.setattr(
        VLAService,
        "plan_trajectory",
        staticmethod(lambda **kwargs: {
            "status": "success",
            "plan": [kwargs.get("current_node") or "Building Elevator Lobby and Stairwell"],
            "message": "Deterministic offline trajectory.",
        }),
    )
    res = client.post(
        "/api/query-planner",
        json={
            "user_query": "Navigate to the golden_door",
            "current_node": "Building Elevator Lobby and Stairwell",
            "engine": "gemini-pro",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "success"
    assert len(data["plan"]) >= 1
    assert isinstance(data["waypoints"], list)
    assert len(data["waypoints"]) >= 1


def test_node_detail_not_found():
    response = client.get("/api/node/nonexistent_room")
    assert response.status_code == 404


def test_runtime_config_and_google_oauth_verify(monkeypatch):
    client.cookies.clear()
    monkeypatch.setenv("ADMIN_EMAIL", "owner@spatialos.org")
    cfg_res = client.get("/api/config")
    assert cfg_res.status_code == 200
    cfg = cfg_res.json()
    assert cfg["service"] == "SPATIAL_OS Cloud"
    assert "googleClientId" in cfg

    assert is_synthetic_or_guest_email("guest@spatialos.cloud") is True
    assert is_synthetic_or_guest_email("architect@spatialos.ai") is True
    assert is_synthetic_or_guest_email("buyer@example.com") is True
    assert is_synthetic_or_guest_email("owner@spatialos.org") is False
    assert _sync_user_to_firestore({"email": "architect@spatialos.ai"}) is False
    assert _sync_payment_to_firestore({"user_email": "buyer@example.com"}) is False

    unauth_session_res = client.get("/api/auth/session")
    assert unauth_session_res.status_code == 200
    assert unauth_session_res.json() == {"authenticated": False}

    unverified_spoof = client.post(
        "/api/auth/google/verify",
        json={"email": "owner@spatialos.org"},
    )
    assert unverified_spoof.status_code == 401

    async def _fake_verify_oauth_identity(payload):
        token = payload.firebaseIdToken or payload.idToken
        if not token:
            raise HTTPException(status_code=401, detail="Valid token required.")
        if token == "fake-fb-architect":
            return ("architect@spatialos.ai", "Lead Architect", None)
        if token == "fake-id-admin":
            return ("owner@spatialos.org", "Project Owner", None)
        raise HTTPException(status_code=401, detail="Invalid token.")

    monkeypatch.setattr(main, "_verify_oauth_identity", _fake_verify_oauth_identity)

    unauth_overview = client.get("/api/admin/overview?admin_email=owner@spatialos.org")
    assert unauth_overview.status_code == 401

    unauth_tier_override = client.post(
        "/api/admin/user-tier",
        json={
            "admin_email": "owner@spatialos.org",
            "target_email": "architect@spatialos.ai",
            "workspace_id": "architect_spatialos_ai",
            "tier": "pro",
        },
    )
    assert unauth_tier_override.status_code == 401

    client.post(
        "/api/workspace/tier",
        json={"workspace_id": "architect_spatialos_ai", "tier": "free"},
    )
    auth_res = client.post(
        "/api/auth/google/verify",
        json={"firebaseIdToken": "fake-fb-architect"},
    )
    assert auth_res.status_code == 200
    auth_data = auth_res.json()
    assert auth_data["success"] is True
    assert "session_token" in auth_data
    user_token = auth_data["session_token"]
    verified_user = verify_session_token(user_token)
    assert verified_user is not None
    assert verified_user["email"] == "architect@spatialos.ai"
    assert verified_user["is_admin"] is False
    assert auth_data["profile"]["email"] == "architect@spatialos.ai"
    assert auth_data["profile"]["name"] == "Lead Architect"
    assert auth_data["profile"]["is_admin"] is False
    assert auth_data["workspace"]["workspace_id"] == "architect_spatialos_ai"
    assert auth_data["workspace"]["tier"] == "free"

    session_res = client.get(
        "/api/auth/session",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert session_res.status_code == 200
    session_data = session_res.json()
    assert session_data["authenticated"] is True
    assert session_data["profile"]["email"] == "architect@spatialos.ai"
    assert "session_token" in session_data

    forbidden_res = client.get(
        "/api/admin/overview?admin_email=architect@spatialos.ai",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert forbidden_res.status_code == 403

    forbidden_tier_res = client.post(
        "/api/admin/user-tier",
        headers={"Authorization": f"Bearer {user_token}"},
        json={
            "admin_email": "owner@spatialos.org",
            "target_email": "architect@spatialos.ai",
            "workspace_id": "architect_spatialos_ai",
            "tier": "pro",
        },
    )
    assert forbidden_tier_res.status_code == 403

    admin_res = client.post(
        "/api/auth/google/verify",
        json={"idToken": "fake-id-admin"},
    )
    assert admin_res.status_code == 200
    admin_data = admin_res.json()
    assert admin_data["profile"]["is_admin"] is True
    assert admin_data["profile"]["role"] == "admin"
    admin_token = admin_data["session_token"]
    verified_admin = verify_session_token(admin_token)
    assert verified_admin is not None
    assert verified_admin["is_admin"] is True

    overview_res = client.get(
        "/api/admin/overview?admin_email=owner@spatialos.org",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert overview_res.status_code == 200
    overview = overview_res.json()
    assert overview["status"] == "ok"
    assert overview["database"]["region"] == "asia-northeast1"
    assert overview["total_users"] >= 2

    admin_override_res = client.post(
        "/api/admin/user-tier",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "admin_email": "owner@spatialos.org",
            "target_email": "architect@spatialos.ai",
            "workspace_id": "architect_spatialos_ai",
            "tier": "pro",
        },
    )
    assert admin_override_res.status_code == 200
    assert admin_override_res.json()["workspace"]["tier"] == "pro"

    reset_res = client.post(
        "/api/admin/user-tier",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "admin_email": "owner@spatialos.org",
            "target_email": "architect@spatialos.ai",
            "workspace_id": "architect_spatialos_ai",
            "tier": "free",
        },
    )
    assert reset_res.status_code == 200
    assert reset_res.json()["workspace"]["tier"] == "free"

    logout_res = client.post("/api/auth/logout")
    assert logout_res.status_code == 200
    assert logout_res.json() == {"success": True}
    client.cookies.clear()


def test_upload_size_limit_and_rate_limiting(monkeypatch):
    def _offline_planner(**kwargs):
        raise RuntimeError("Offline mocked Gemini API")

    monkeypatch.setattr(VLAService, "plan_trajectory", staticmethod(_offline_planner))
    oversized_bytes = b"x" * (15 * 1024 * 1024 + 128)
    files = [("images", ("huge.jpg", io.BytesIO(oversized_bytes), "image/jpeg"))]
    upload_res = client.post(
        "/api/upload-node",
        data={"node_name": "Oversized Room", "engine": "gemini-flash", "workspace_id": "default"},
        files=files,
    )
    assert upload_res.status_code == 413

    test_ip = "203.0.113.99"
    _rate_limit_buckets.pop(test_ip, None)
    for _ in range(VLA_RATE_LIMIT_MAX_REQUESTS):
        res = client.post(
            "/api/query-planner",
            headers={"X-Forwarded-For": test_ip},
            json={
                "user_query": "Navigate to the golden_door",
                "current_node": "Building Elevator Lobby and Stairwell",
                "engine": "gemini-pro",
            },
        )
        assert res.status_code == 200

    throttled_res = client.post(
        "/api/query-planner",
        headers={"X-Forwarded-For": test_ip},
        json={
            "user_query": "Navigate to the golden_door",
            "current_node": "Building Elevator Lobby and Stairwell",
            "engine": "gemini-pro",
        },
    )
    assert throttled_res.status_code == 429
    _rate_limit_buckets.pop(test_ip, None)
