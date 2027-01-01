from fastapi.testclient import TestClient

from main import app
from models import SpatialNode


def test_list_sample_scenes_contains_three_presets():
    client = TestClient(app)
    res = client.get("/api/sample-scenes")
    assert res.status_code == 200
    scenes = res.json()["scenes"]
    ids = {s["id"] for s in scenes}
    assert ids == {"robotics-lab", "smart-apartment", "warehouse-aisle"}
    names = {s["name"] for s in scenes}
    assert names == {"Robotics Lab", "Smart Apartment", "Warehouse Aisle"}
    for s in scenes:
        assert s["anchors_count"] >= 4
        assert s["objects_count"] >= 2
        assert s["keypoints_count"] == 8


def test_load_sample_scenes_end_to_end_zero_quota_and_valid_benchmarks():
    client = TestClient(app)
    ws_id = "sample_showcase_test_ws"

    ws_before = client.get(f"/api/workspace?workspace_id={ws_id}").json()
    scans_before = ws_before["scans_used"]

    for scene_id, expected_name in (
        ("robotics-lab", "Robotics Lab"),
        ("smart-apartment", "Smart Apartment"),
        ("warehouse-aisle", "Warehouse Aisle"),
    ):
        load_res = client.post(f"/api/sample-scenes/{scene_id}/load?workspace_id={ws_id}")
        assert load_res.status_code == 200
        payload = load_res.json()
        assert payload["status"] == "loaded"
        assert payload["node_name"] == expected_name
        assert payload["parametric_svg"].startswith("data:image/svg+xml;base64,")
        assert len(payload["locations"]) >= 6

        # Strict Pydantic parity check
        parsed_node = SpatialNode(**payload["topology"])
        assert parsed_node.node_name == expected_name

        # Benchmark evaluator check: orthogonal rectangles & valid scene-graph relations
        bench_res = client.get(
            f"/api/node/{expected_name}/benchmark?workspace_id={ws_id}&format=json"
        )
        assert bench_res.status_code == 200
        bench = bench_res.json()
        assert bench["wall_orthogonality"]["orthogonality_score"] == 1.0
        assert bench["wall_orthogonality"]["mean_angle_error_deg"] == 0.0
        assert bench["scene_graph_f1"]["composite_graph_f1"] == 1.0
        assert bench["nav2_clearance"]["total_waypoint_count"] >= 6

    ws_after = client.get(f"/api/workspace?workspace_id={ws_id}").json()
    assert ws_after["scans_used"] == scans_before

    missing_res = client.post(f"/api/sample-scenes/nonexistent-room/load?workspace_id={ws_id}")
    assert missing_res.status_code == 404
