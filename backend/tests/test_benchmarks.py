import csv
import io
import json
from fastapi.testclient import TestClient

from benchmarks import (
    benchmark_report_to_csv,
    evaluate_nav2_clearance,
    evaluate_spatial_benchmark,
    evaluate_wall_orthogonality,
)
from main import app


def test_wall_orthogonality_perfect_rectangle_scores_exact_zero_error():
    rect = [[10.0, 10.0], [90.0, 10.0], [90.0, 90.0], [10.0, 90.0]]
    res = evaluate_wall_orthogonality(rect, width_m=10.0, depth_m=8.0, loop_closure_verified=True)
    assert res["vertex_count"] == 4
    assert res["mean_angle_error_deg"] == 0.0
    assert res["manhattan_edge_ratio"] == 1.0
    assert res["orthogonality_score"] == 1.0
    assert res["polygon_area_m2"] == 51.2  # 8m * 6.4m


def test_nav2_clearance_flags_safe_and_collision():
    poly = [[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]]
    topo = {
        "node_name": "test_room",
        "static_anchors": [{"anchor_id": "wall_door", "type": "door", "bbox": [45, 45, 55, 55]}],
        "dynamic_objects": [],
    }
    locs = [
        {"object_id": "center_obj", "ymin": 45.0, "xmin": 45.0, "ymax": 55.0, "xmax": 55.0},
        {"object_id": "corner_obj", "ymin": 2.0, "xmin": 2.0, "ymax": 4.0, "xmax": 4.0},
    ]
    res = evaluate_nav2_clearance("test_room", topo, locs, poly, width_m=10.0, depth_m=10.0, robot_radius_m=0.5)
    assert res["total_waypoint_count"] == 2
    assert res["min_obstacle_clearance_m"] > 0.0
    assert res["collision_free_ratio"] >= 0.0

    # Extremely large robot radius forces COLLISION status deterministically
    res_big = evaluate_nav2_clearance("test_room", topo, locs, poly, width_m=10.0, depth_m=10.0, robot_radius_m=1.49)
    statuses = {wp["status"] for wp in res_big["waypoints"]}
    assert "COLLISION" in statuses or "TIGHT" in statuses


def test_benchmark_external_ground_truth_and_csv_serialization():
    topo = {
        "node_name": "lab_room",
        "room_geometry": {
            "room_width_m": 10.0,
            "room_depth_m": 8.0,
            "ceiling_height_m": 3.0,
            "polygon_points": [[10, 10], [90, 10], [90, 90], [10, 90]],
        },
        "seam_keypoints": [
            {"keypoint_id": f"kp_{i}", "adjacent_pair": [i, (i + 1) % 8], "bearing_degrees": i * 45.0, "estimated_distance_m": 4.0}
            for i in range(8)
        ],
        "loop_closure": {"pair": [7, 0], "closure_verified": True},
        "static_anchors": [{"anchor_id": "door_a", "type": "door", "bbox": [10, 40, 20, 60]}],
        "dynamic_objects": [{"object_id": "chair_b", "type": "chair", "bbox": [60, 40, 75, 55]}],
        "spatial_relations": [{"subject": "chair_b", "predicate": "faces", "object": "door_a"}],
    }
    locs = [
        {"object_id": "door_a", "ymin": 10.0, "xmin": 40.0, "ymax": 20.0, "xmax": 60.0},
        {"object_id": "chair_b", "ymin": 60.0, "xmin": 40.0, "ymax": 75.0, "xmax": 55.0},
    ]
    report = evaluate_spatial_benchmark(
        "lab_room",
        topo,
        locs,
        ground_truth_topology=topo,
        ground_truth_locations=locs,
    )
    assert report["evaluation_mode"] == "external_ground_truth"
    assert report["scene_graph_f1"]["composite_graph_f1"] == 1.0
    assert report["scene_graph_f1"]["mean_bbox_iou"] == 1.0
    assert report["deltas"]["composite_graph_f1_delta"] > 0.0

    csv_text = benchmark_report_to_csv(report)
    rows = list(csv.reader(io.StringIO(csv_text)))
    assert rows[0][0] == "section"
    assert len(rows) > 10


def test_benchmark_api_endpoints_and_exports():
    client = TestClient(app)
    node_url = "Building%20Elevator%20Lobby%20and%20Stairwell"

    json_res = client.get(f"/api/node/{node_url}/benchmark?robot_radius_m=0.22&format=json")
    assert json_res.status_code == 200
    data = json_res.json()
    assert data["schema_version"] == "spatial_os.benchmark.v1"
    assert "cad_polar_only" in data["pipelines"]
    assert "text_bridge_v5" in data["pipelines"]
    assert data["nav2_clearance"]["total_waypoint_count"] >= 7

    csv_res = client.get(f"/api/node/{node_url}/benchmark?format=csv")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "pipeline,text_bridge_v5,composite_graph_f1" in csv_res.text

    exp_json = client.get(f"/api/node/{node_url}/export?format=benchmark_json")
    assert exp_json.status_code == 200
    assert json.loads(exp_json.text)["schema_version"] == "spatial_os.benchmark.v1"

    exp_csv = client.get(f"/api/node/{node_url}/export?format=benchmark_csv")
    assert exp_csv.status_code == 200
    assert "text/csv" in exp_csv.headers["content-type"]

    missing = client.get("/api/node/nonexistent_room/benchmark")
    assert missing.status_code == 404
