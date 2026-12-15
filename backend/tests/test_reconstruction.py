import io
import json
import numpy as np
from PIL import Image
from fastapi.testclient import TestClient

from main import app
from reconstruction import (
    SPLAT_DTYPE,
    build_spatial_reconstruction,
    solve_bundle_adjusted_8sector_poses,
    stitch_equirectangular_panorama,
    lift_panoramic_point_cloud,
    synthesize_3dgs_splat_buffer,
    synthesize_nerf_radiance_grid,
)


def _make_synthetic_topology() -> dict:
    return {
        "node_name": "Synthetic Test Atrium",
        "room_geometry": {
            "shape": "rectangular",
            "approx_dimensions": "8.0m x 6.0m x 3.0m",
            "room_width_m": 8.0,
            "room_depth_m": 6.0,
            "ceiling_height_m": 3.0,
            "camera_height_m": 1.55,
            "polygon_points": [
                [12.0, 12.0],
                [88.0, 12.0],
                [88.0, 88.0],
                [12.0, 88.0],
            ],
        },
        "seam_keypoints": [
            {"keypoint_id": f"kp_{i}", "adjacent_pair": [i, (i + 1) % 8], "bearing_degrees": i * 45.0, "estimated_distance_m": 3.5}
            for i in range(8)
        ],
        "static_anchors": [
            {
                "anchor_id": "main_door",
                "type": "Door",
                "cardinal_direction": "N",
                "description": "Brushed brass double door",
                "bbox": [10.0, 42.0, 24.0, 58.0],
                "height_m": 2.2,
            }
        ],
        "dynamic_objects": [
            {
                "object_id": "lobby_planter",
                "type": "Decor",
                "cardinal_direction": "SE",
                "description": "Indoor ficus planter",
                "bbox": [60.0, 65.0, 74.0, 78.0],
                "height_m": 1.4,
            }
        ],
    }


def _make_synthetic_sectors(width: int = 160, height: int = 120) -> list:
    sectors = []
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    for k in range(8):
        phase = k * 0.785398
        r = 110.0 + 55.0 * np.sin(xx * 0.14 + phase) + 20.0 * np.cos(yy * 0.08)
        g = 100.0 + 45.0 * np.cos(xx * 0.11 - phase) + 25.0 * np.sin(yy * 0.06)
        b = 120.0 + 40.0 * np.sin((xx + yy) * 0.09 + phase)
        arr = np.stack([r, g, b], axis=-1)
        arr = np.clip(arr * (0.92 + 0.02 * (k % 5)), 15.0, 240.0).astype(np.uint8)
        sectors.append(arr)
    return sectors


def test_bundle_adjustment_exact_2pi_closure():
    topo = _make_synthetic_topology()
    sectors = _make_synthetic_sectors()
    poses, residual_deg = solve_bundle_adjusted_8sector_poses(sectors, topo)

    assert len(poses) == 8
    assert residual_deg >= 0.0
    sum_delta_yaw = sum(p["delta_yaw_deg"] for p in poses)
    assert abs(sum_delta_yaw - 360.0) < 1e-3

    for pose in poses:
        assert len(pose["gain_rgb"]) == 3
        for gain in pose["gain_rgb"]:
            assert 0.82 <= gain <= 1.22


def test_equirectangular_panorama_and_point_cloud_no_nans():
    topo = _make_synthetic_topology()
    sectors = _make_synthetic_sectors()
    poses, _ = solve_bundle_adjusted_8sector_poses(sectors, topo)
    room_dims = (8.0, 3.0, 6.0, 1.55)

    equirect = stitch_equirectangular_panorama(
        sector_arrays=sectors,
        camera_poses=poses,
        map_image_array=None,
        room_dims_m=room_dims,
        width=512,
        height=256,
        topology=topo,
    )
    buf = io.BytesIO()
    Image.fromarray(equirect, mode="RGB").save(buf, format="JPEG", quality=80)
    jpeg_bytes = buf.getvalue()
    assert jpeg_bytes.startswith(b"\xff\xd8")
    with Image.open(io.BytesIO(jpeg_bytes)) as decoded:
        assert decoded.size == (512, 256)

    pts_xyz, pts_normals, pts_rgb, pts_sem = lift_panoramic_point_cloud(
        equirect_rgb=equirect,
        map_image_array=None,
        topology=topo,
        locations=None,
        room_dims_m=room_dims,
        target_points=8192,
    )
    assert pts_xyz.shape[0] > 0
    assert pts_xyz.shape == (pts_xyz.shape[0], 3)
    assert np.all(np.isfinite(pts_xyz))
    assert np.all(np.isfinite(pts_normals))
    norms = np.linalg.norm(pts_normals, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-3)
    assert pts_rgb.dtype == np.uint8
    assert set(np.unique(pts_sem).tolist()).issubset({0, 1, 2, 3, 4})


def test_3dgs_splat_binary_32byte_stride():
    topo = _make_synthetic_topology()
    sectors = _make_synthetic_sectors()
    bundle = build_spatial_reconstruction(topo, source_images=sectors)

    splat_bytes = synthesize_3dgs_splat_buffer(
        bundle.points_xyz,
        bundle.points_normals,
        bundle.points_rgb,
        bundle.points_semantic,
        topo,
    )
    assert len(splat_bytes) > 0
    assert len(splat_bytes) % 32 == 0

    splats = np.frombuffer(splat_bytes, dtype=SPLAT_DTYPE)
    assert splats.shape[0] == len(splat_bytes) // 32
    assert np.all(np.isfinite(splats["xyz"]))
    assert np.all(np.isfinite(splats["scale"]))
    assert np.all(splats["scale"] > 0.0)


def test_nerf_volume_shape_and_range():
    topo = _make_synthetic_topology()
    sectors = _make_synthetic_sectors()
    bundle = build_spatial_reconstruction(topo, source_images=sectors)

    nerf_vol = synthesize_nerf_radiance_grid(
        bundle.points_xyz,
        bundle.points_rgb,
        topo,
        locations=None,
        room_dims_m=(8.0, 3.0, 6.0, 1.55),
        grid_shape=(64, 32, 64),
    )
    assert nerf_vol.shape == (64, 32, 64, 4)
    assert nerf_vol.dtype == np.uint8
    assert int(np.count_nonzero(nerf_vol[:, :, :, 3])) > 0


def test_reconstruction_and_3d_export_api_endpoints():
    client = TestClient(app)
    node_url = "Building%20Elevator%20Lobby%20and%20Stairwell"

    rec_res = client.get(f"/api/node/{node_url}/reconstruction")
    assert rec_res.status_code == 200
    rec = rec_res.json()
    assert rec["node_name"] == "Building Elevator Lobby and Stairwell"
    assert rec["stats"]["point_count"] > 0
    assert rec["stats"]["splat_count"] > 0
    assert rec["stats"]["nerf_grid_shape"] == [64, 32, 64]
    assert len(rec["camera_poses"]) == 8
    assert rec["panorama_equirect_b64"].startswith("data:image/jpeg;base64,")
    assert len(rec["point_cloud_b64"]) > 0
    assert len(rec["splat_binary_b64"]) > 0
    assert len(rec["nerf_grid_b64"]) > 0

    ply_res = client.get(f"/api/node/{node_url}/export?format=ply")
    assert ply_res.status_code == 200
    assert ply_res.content.startswith(b"ply\nformat binary_little_endian 1.0")

    splat_res = client.get(f"/api/node/{node_url}/export?format=splat")
    assert splat_res.status_code == 200
    assert len(splat_res.content) > 0
    assert len(splat_res.content) % 32 == 0

    nerf_res = client.get(f"/api/node/{node_url}/export?format=nerf_grid")
    assert nerf_res.status_code == 200
    nerf_json = json.loads(nerf_res.content.decode("utf-8"))
    assert nerf_json["resolution"] == [64, 32, 64]
    assert nerf_json["encoding"] == "zlib_uint8_rgba_sigma"
    assert len(nerf_json["data_b64"]) > 0

    missing_res = client.get("/api/node/nonexistent_room/reconstruction")
    assert missing_res.status_code == 404


def test_unicode_node_name_export_header_ascii_safe():
    from main import store

    client = TestClient(app)
    ws_id = "unicode_export_test_ws"
    node_name = "서울_회의실_3F"
    topo = _make_synthetic_topology()
    topo["node_name"] = node_name
    store.save_node(
        workspace_id=ws_id,
        node_name=node_name,
        topology=topo,
        locations=[],
        map_image="/default_blueprint.png",
        parametric_svg="",
        images=[],
        increment_scan=False,
    )

    for fmt in ("svg", "ply", "splat", "nerf_grid"):
        res = client.get(f"/api/node/{node_name}/export?format={fmt}&workspace_id={ws_id}")
        assert res.status_code == 200
        disp = res.headers.get("content-disposition", "")
        disp.encode("latin-1")
        assert "filename=" in disp

