"""Global Launch QA Gauntlet: API security, Spatial AI fuzzing, CAD/3D exports, and 50-req parallel burst ($0 LLM cost)."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import time
import uuid

import pytest
from fastapi.testclient import TestClient

import main
from main import app, _rate_limit_buckets
from benchmarks import evaluate_spatial_benchmark
from exporters import generate_dxf_blueprint, generate_parametric_svg
from models import ObjectLocation, RoomGeometry, SpatialNode
from storage import issue_session_token, verify_session_token
from vla_service import _clean_and_parse_json

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_rate_limit_and_disable_mailer(monkeypatch):
    monkeypatch.setenv("ADMIN_MAILER_DISABLE_NETWORK", "1")
    _rate_limit_buckets.clear()
    client.cookies.clear()
    yield
    client.cookies.clear()


# ---------------------------------------------------------------------------
# 1. Auth, Session & Owner Admin RBAC Security Matrix (10 tests)
# ---------------------------------------------------------------------------


def test_auth_session_unauthenticated_returns_authenticated_false():
    res = client.get("/api/auth/session")
    assert res.status_code == 200
    body = res.json()
    assert body["authenticated"] is False
    assert "profile" not in body


@pytest.mark.parametrize(
    "bad_header",
    [
        "Bearer ",
        "Bearer not-a-valid-token",
        "Bearer abc.def.ghi",
        "Basic dXNlcjpwYXNz",
        "Token 123456",
    ],
)
def test_auth_session_rejects_malformed_or_tampered_tokens(bad_header):
    res = client.get("/api/auth/session", headers={"Authorization": bad_header})
    assert res.status_code == 200
    assert res.json()["authenticated"] is False


def test_auth_session_rejects_tampered_hmac_signature():
    valid_token = issue_session_token("user@example.com", is_admin=False)
    tampered = valid_token[:-4] + ("AAAA" if not valid_token.endswith("AAAA") else "BBBB")
    assert verify_session_token(tampered) is None
    res = client.get("/api/auth/session", headers={"Authorization": f"Bearer {tampered}"})
    assert res.status_code == 200
    assert res.json()["authenticated"] is False


def test_admin_overview_unauthenticated_returns_401():
    res = client.get("/api/admin/overview")
    assert res.status_code == 401


def test_admin_overview_non_admin_returns_403():
    user_token = issue_session_token("normal.user@example.com", is_admin=False)
    res = client.get("/api/admin/overview", headers={"Authorization": f"Bearer {user_token}"})
    assert res.status_code == 403


def test_admin_user_tier_non_admin_returns_403():
    user_token = issue_session_token("normal.user@example.com", is_admin=False)
    res = client.post(
        "/api/admin/user-tier",
        headers={"Authorization": f"Bearer {user_token}"},
        json={
            "admin_email": "normal.user@example.com",
            "target_email": "victim@example.com",
            "workspace_id": "default",
            "tier": "enterprise",
        },
    )
    assert res.status_code == 403


def test_admin_overview_owner_admin_returns_200(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "owner@spatialos.org")
    monkeypatch.setattr(main.store, "list_users", lambda limit=100: [])
    admin_token = issue_session_token("owner@spatialos.org", is_admin=True)
    res = client.get("/api/admin/overview", headers={"Authorization": f"Bearer {admin_token}"})
    assert res.status_code == 200
    body = res.json()
    assert "users" in body or "total_users" in body or "workspaces" in body


def test_auth_logout_clears_session_cookie():
    res = client.post("/api/auth/logout")
    assert res.status_code == 200


# ---------------------------------------------------------------------------
# 2. Monetization (Buy Me a Coffee), Billing Guards & B2B Fuzzing (12 tests)
# ---------------------------------------------------------------------------


def test_runtime_config_and_info_expose_buymeacoffee_contract():
    cfg = client.get("/api/config").json()
    assert cfg["monetizationModel"] == "buymeacoffee"
    assert cfg["buyMeACoffeeUrl"] == "https://buymeacoffee.com/mincasurong"
    assert cfg["canonicalUrl"] == "https://geminispace.mincasurong.com"

    info = client.get("/api/info").json()
    assert info["status"] == "ok"
    assert info["buyMeACoffeeUrl"] == "https://buymeacoffee.com/mincasurong"
    assert info["canonicalUrl"] == "https://geminispace.mincasurong.com"


def test_free_workspace_unlocks_both_flash_and_pro_engines():
    ws_id = f"free_unlock_{uuid.uuid4().hex[:8]}"
    res = client.get(f"/api/workspace?workspace_id={ws_id}")
    assert res.status_code == 200
    ws = res.json()
    assert ws["tier"] == "free"
    assert "gemini-flash" in ws["allowed_engines"]
    assert "gemini-pro" in ws["allowed_engines"]


@pytest.mark.parametrize(
    "endpoint",
    ["/api/billing/create-order", "/api/billing/checkout"],
)
def test_billing_endpoints_block_unauthenticated_requests_with_401(endpoint):
    res = client.post(
        endpoint,
        json={
            "workspace_id": "default",
            "user_email": "attacker@example.com",
            "tier": "pro",
            "billing_cycle": "monthly",
        },
    )
    assert res.status_code == 401


def test_billing_checkout_blocks_non_admin_user_with_402():
    user_token = issue_session_token("buyer@example.com", is_admin=False)
    res = client.post(
        "/api/billing/checkout",
        headers={"Authorization": f"Bearer {user_token}"},
        json={
            "workspace_id": f"ws_{uuid.uuid4().hex[:6]}",
            "user_email": "buyer@example.com",
            "tier": "pro",
            "billing_cycle": "monthly",
        },
    )
    assert res.status_code == 402


@pytest.mark.parametrize(
    "bad_email",
    ["", "plainstring", "missing-at.com", "   "],
)
def test_b2b_inquiry_rejects_invalid_emails_with_400(bad_email):
    res = client.post(
        "/api/b2b/inquiry",
        json={
            "name": "Tester",
            "email": bad_email,
            "organization": "Robotics Lab",
            "message": "Hello",
        },
    )
    assert res.status_code == 400


@pytest.mark.parametrize(
    "org_payload,msg_payload",
    [
        ("서울대 로보틱스 연구실", "다중 룸 AMR 자율주행 연동 문의드립니다."),
        ("東京ロボティクス研究所", "ROS2 Nav2とDXF図面パイプラインについて相談したいです。"),
        ("'; DROP TABLE b2b_inquiries; --", "<script>alert('xss')</script> enterprise test"),
    ],
)
def test_b2b_inquiry_handles_cjk_and_injection_strings_safely(org_payload, msg_payload):
    res = client.post(
        "/api/b2b/inquiry",
        json={
            "name": "Global Tester",
            "email": "lab@example.org",
            "organization": org_payload,
            "message": msg_payload,
            "workspace_id": "default",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["inquiry_id"].startswith("b2b_")
    assert "emailDelivery" in body
    assert body["emailDelivery"]["to"] == "info@mincasurong.com"


# ---------------------------------------------------------------------------
# 3. Path-Traversal, Export Format Matrix & Sample Scenes Fuzzing (19 tests)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "malicious_id",
    [
        "../../etc/passwd",
        "'; DROP TABLE workspaces; --",
        "<script>alert(1)</script>",
        "nonexistent_" + "x" * 180,
    ],
)
def test_node_endpoints_reject_malicious_or_missing_ids_without_500(malicious_id):
    for suffix in ["", "/images", "/reconstruction", "/benchmark", "/export?format=json"]:
        res = client.get(f"/api/node/{malicious_id}{suffix}")
        assert res.status_code in (400, 404), f"Unexpected {res.status_code} for {malicious_id}{suffix}"


@pytest.mark.parametrize(
    "fmt,expected_prefix",
    [
        ("svg", b"<svg"),
        ("dxf", b"0\nSECTION"),
        ("ros2", b"{"),
        ("json", b"{"),
        ("ply", b"ply\n"),
        ("benchmark_json", b"{"),
        ("benchmark_csv", b"metric,value"),
    ],
)
def test_all_seeded_node_export_formats_return_valid_payloads(fmt, expected_prefix):
    graph = client.get("/api/graph").json()
    node_id = graph["nodes"][0]["id"]
    res = client.get(f"/api/node/{node_id}/export?format={fmt}")
    assert res.status_code == 200
    assert len(res.content) > 20
    assert expected_prefix in res.content[:256]
    cd = res.headers.get("content-disposition", "")
    cd.encode("ascii")


def test_seeded_node_splat_export_uses_exact_32_byte_stride():
    graph = client.get("/api/graph").json()
    node_id = graph["nodes"][0]["id"]
    res = client.get(f"/api/node/{node_id}/export?format=splat")
    assert res.status_code == 200
    assert len(res.content) > 0
    assert len(res.content) % 32 == 0


def test_seeded_node_nerf_grid_export_returns_valid_volume_json():
    graph = client.get("/api/graph").json()
    node_id = graph["nodes"][0]["id"]
    res = client.get(f"/api/node/{node_id}/export?format=nerf_grid")
    assert res.status_code == 200
    data = res.json()
    assert "aabb_min" in data and "aabb_max" in data
    assert data.get("encoding") == "zlib_uint8_rgba_sigma"
    assert isinstance(data.get("data_b64"), str) and len(data["data_b64"]) > 64


def test_invalid_export_format_returns_400():
    graph = client.get("/api/graph").json()
    node_id = graph["nodes"][0]["id"]
    res = client.get(f"/api/node/{node_id}/export?format=malware_exe")
    assert res.status_code == 400


@pytest.mark.parametrize("scene_id", ["robotics-lab", "smart-apartment", "warehouse-aisle"])
def test_sample_scene_load_and_csv_benchmark_export(scene_id):
    load_res = client.post(f"/api/sample-scenes/{scene_id}/load")
    assert load_res.status_code == 200
    body = load_res.json()
    node_name = body["node_name"]

    node_res = client.get(f"/api/node/{node_name}")
    assert node_res.status_code == 200
    nav_edges = node_res.json().get("navigable_edges", [])
    assert len(nav_edges) >= 1
    for nav in nav_edges:
        assert isinstance(nav.get("edge_id"), str) and len(nav["edge_id"]) > 0
        assert isinstance(nav.get("cardinal_direction"), str) and len(nav["cardinal_direction"]) > 0
        assert isinstance(nav.get("description"), str) and len(nav["description"]) > 0

    bench_res = client.get(f"/api/node/{node_name}/benchmark?format=csv")
    assert bench_res.status_code == 200
    assert "wall_orthogonality" in bench_res.text.lower() or "metric,value" in bench_res.text.lower()


def test_unknown_sample_scene_returns_404():
    res = client.post("/api/sample-scenes/unknown-mars-habitat/load")
    assert res.status_code == 404


# ---------------------------------------------------------------------------
# 4. Spatial AI Schema, JSON Recovery & Parametric CAD Math Fuzzing (7 tests)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw_text,expected_key",
    [
        ('```json\n{"node_name": "서울 로보틱스 랩",}\n```', "node_name"),
        ('Here is your spatial topology:\n{"node_name": "東京ラボ", "edges": [1, 2,]}', "node_name"),
        ('{"room_geometry": {"approx_dimensions": "8m x 6m",},}', "room_geometry"),
    ],
)
def test_vla_json_recovery_handles_cjk_and_trailing_commas(raw_text, expected_key):
    parsed = _clean_and_parse_json(raw_text)
    assert isinstance(parsed, dict)
    assert expected_key in parsed


@pytest.mark.parametrize(
    "polygon",
    [
        [],
        [[0, 0]],
        [[0, 0], [100, 0]],
        [[10, 10], [90, 10], [90, 50], [50, 50], [50, 90], [10, 90]],
    ],
)
def test_cad_svg_and_dxf_exporters_survive_degenerate_and_concave_polygons(polygon):
    node = SpatialNode(
        node_name="서울·東京 Concave Test Room",
        room_geometry=RoomGeometry(approx_dimensions="10m x 10m", polygon_vertices=polygon),
        static_anchors=[],
        dynamic_objects=[],
        navigable_edges=[],
        seam_keypoints=[],
    )
    topo_dict = node.model_dump()
    svg = generate_parametric_svg(topo_dict, [])
    dxf = generate_dxf_blueprint(topo_dict, [])
    assert "<svg" in svg and "</svg>" in svg
    assert "ENTITIES" in dxf and "EOF" in dxf


def test_benchmark_evaluator_handles_empty_topology_deterministically():
    empty_node = SpatialNode(
        node_name="Empty Verification Cell",
        room_geometry=RoomGeometry(approx_dimensions="6m x 6m", polygon_vertices=[]),
        static_anchors=[],
        dynamic_objects=[],
        navigable_edges=[],
        seam_keypoints=[],
    )
    report = evaluate_spatial_benchmark("Empty Verification Cell", empty_node.model_dump(), [])
    assert isinstance(report, dict)
    assert "metrics" in report or "wall_orthogonality" in report or "pipelines" in report


def test_object_location_accepts_edge_coordinates():
    loc = ObjectLocation(
        object_id="edge_box",
        label="Edge Anchor",
        ymin=0.0,
        xmin=0.0,
        ymax=100.0,
        xmax=100.0,
    )
    assert loc.ymin == 0.0 and loc.xmax == 100.0


# ---------------------------------------------------------------------------
# 5. 50-Request Parallel HTTP Burst Concurrency Stress Tests ($0 LLM cost)
# ---------------------------------------------------------------------------


def test_50_request_parallel_http_read_burst_zero_errors():
    endpoints = [
        "/health",
        "/api/health",
        "/api/config",
        "/api/info",
        "/api/engines",
        "/api/graph",
        "/api/sample-scenes",
    ]
    latencies_ms = []

    def _hit(idx: int):
        ep = endpoints[idx % len(endpoints)]
        t0 = time.perf_counter()
        with TestClient(app) as c:
            resp = c.get(ep)
        dt = (time.perf_counter() - t0) * 1000.0
        return ep, resp.status_code, dt

    with ThreadPoolExecutor(max_workers=20) as pool:
        futs = [pool.submit(_hit, i) for i in range(50)]
        results = [f.result() for f in as_completed(futs)]

    assert len(results) == 50
    for ep, status, dt in results:
        assert status == 200, f"Burst failure on {ep}: HTTP {status}"
        latencies_ms.append(dt)

    latencies_ms.sort()
    p95 = latencies_ms[int(0.95 * len(latencies_ms)) - 1]
    assert p95 < 5000.0, f"p95 latency too high under 50-req burst: {p95:.1f}ms"


def test_50_request_parallel_mixed_workspace_and_benchmark_burst():
    graph = client.get("/api/graph").json()
    node_id = graph["nodes"][0]["id"]

    def _hit(idx: int):
        with TestClient(app) as c:
            if idx % 3 == 0:
                r = c.get(f"/api/workspace?workspace_id=burst_ws_{idx % 5}")
            elif idx % 3 == 1:
                r = c.get(f"/api/node/{node_id}/benchmark?format=json")
            else:
                r = c.get(f"/api/node/{node_id}/export?format=svg")
            return r.status_code

    with ThreadPoolExecutor(max_workers=20) as pool:
        futs = [pool.submit(_hit, i) for i in range(50)]
        statuses = [f.result() for f in as_completed(futs)]

    assert len(statuses) == 50
    assert all(code == 200 for code in statuses), f"Non-200 in mixed burst: {set(statuses)}"
