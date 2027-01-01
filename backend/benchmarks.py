"""Deterministic Wall-Orthogonality, Topological Scene-Graph F1 & Nav2 Clearance Evaluator.

Zero-LLM reproducible benchmark suite for GeminiSpace (SPATIAL_OS) Paper #5 comparing:
- `cad_polar_only`: Unrefined polar seam-keypoint projection (Step 1.5 baseline)
- `text_bridge_v5`: Full Text-Bridge reconstruction (RGB -> Scene Graph -> CAD Text -> Blueprint)
- Optional external ground-truth evaluation (Precision / Recall / F1 / IoU@0.5)
"""

import csv
import io
import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from exporters import compute_polygon_from_keypoints, derive_default_locations, generate_ros2_mission

DEFAULT_ROBOT_RADIUS_M = 0.22
ORTHO_TOLERANCE_DEG = 10.0


def _parse_room_dims_m(topology: Dict[str, Any]) -> Tuple[float, float, float]:
    rg = topology.get("room_geometry") or {}
    width_m = rg.get("room_width_m")
    depth_m = rg.get("room_depth_m")
    height_m = rg.get("ceiling_height_m")

    if width_m is None or depth_m is None:
        raw_dims = str(rg.get("approx_dimensions") or "")
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", raw_dims)]
        if len(nums) >= 2:
            if width_m is None:
                width_m = nums[0]
            if depth_m is None:
                depth_m = nums[1]
        if len(nums) >= 3 and height_m is None:
            height_m = nums[2]

    w = max(2.0, min(80.0, float(width_m) if width_m is not None else 10.0))
    d = max(2.0, min(80.0, float(depth_m) if depth_m is not None else 7.5))
    h = max(1.8, min(15.0, float(height_m) if height_m is not None else 2.8))
    return w, d, h


def _pct_to_metric_poly(poly_pct: List[List[float]], width_m: float, depth_m: float) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    for pt in poly_pct:
        if isinstance(pt, (list, tuple)) and len(pt) >= 2:
            pts.append((float(pt[0]) * 0.01 * width_m, float(pt[1]) * 0.01 * depth_m))
    return pts


def _polar_baseline_polygon(topology: Dict[str, Any]) -> List[List[float]]:
    """Compute Step 1.5 polar seam-keypoint polygon ignoring refined polygon_points."""
    stripped = dict(topology)
    rg = dict(topology.get("room_geometry") or {})
    rg.pop("polygon_points", None)
    stripped["room_geometry"] = rg
    return compute_polygon_from_keypoints(stripped)


def _point_to_segment_distance(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx = x2 - x1
    dy = y2 - y1
    len_sq = dx * dx + dy * dy
    if len_sq < 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / len_sq))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def _point_to_box_clearance(
    px: float,
    py: float,
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
) -> float:
    dx = max(xmin - px, 0.0, px - xmax)
    dy = max(ymin - py, 0.0, py - ymax)
    return math.hypot(dx, dy)


def _bbox_iou(box_a: Dict[str, Any], box_b: Dict[str, Any]) -> float:
    ay1, ax1 = float(box_a.get("ymin", 0.0)), float(box_a.get("xmin", 0.0))
    ay2, ax2 = float(box_a.get("ymax", 0.0)), float(box_a.get("xmax", 0.0))
    by1, bx1 = float(box_b.get("ymin", 0.0)), float(box_b.get("xmin", 0.0))
    by2, bx2 = float(box_b.get("ymax", 0.0)), float(box_b.get("xmax", 0.0))

    iy1, ix1 = max(ay1, by1), max(ax1, bx1)
    iy2, ix2 = min(ay2, by2), min(ax2, bx2)
    inter = max(0.0, iy2 - iy1) * max(0.0, ix2 - ix1)
    area_a = max(0.0, ay2 - ay1) * max(0.0, ax2 - ax1)
    area_b = max(0.0, by2 - by1) * max(0.0, bx2 - bx1)
    union = area_a + area_b - inter
    if union <= 1e-9:
        return 0.0
    return inter / union


def _safe_f1(precision: float, recall: float) -> float:
    if precision + recall <= 1e-9:
        return 0.0
    return (2.0 * precision * recall) / (precision + recall)


def evaluate_wall_orthogonality(
    poly_pct: List[List[float]],
    width_m: float,
    depth_m: float,
    loop_closure_verified: bool,
) -> Dict[str, Any]:
    pts = _pct_to_metric_poly(poly_pct, width_m, depth_m)
    n = len(pts)
    if n < 3:
        return {
            "vertex_count": n,
            "mean_angle_error_deg": 45.0,
            "max_angle_error_deg": 45.0,
            "orthogonal_edge_ratio": 0.0,
            "manhattan_edge_ratio": 0.0,
            "orthogonality_score": 0.0,
            "polygon_area_m2": 0.0,
            "perimeter_m": 0.0,
            "isoperimetric_quotient": 0.0,
            "loop_closure_verified": bool(loop_closure_verified),
        }

    area_2 = 0.0
    perimeter = 0.0
    edge_devs: List[float] = []
    vertex_devs: List[float] = []

    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area_2 += x1 * y2 - x2 * y1
        edge_len = math.hypot(x2 - x1, y2 - y1)
        perimeter += edge_len
        if edge_len > 1e-6:
            bearing = abs(math.degrees(math.atan2(y2 - y1, x2 - x1))) % 90.0
            edge_devs.append(min(bearing, 90.0 - bearing))

    for i in range(n):
        px, py = pts[(i - 1) % n]
        cx, cy = pts[i]
        nx, ny = pts[(i + 1) % n]
        v1x, v1y = px - cx, py - cy
        v2x, v2y = nx - cx, ny - cy
        l1 = math.hypot(v1x, v1y)
        l2 = math.hypot(v2x, v2y)
        if l1 < 1e-6 or l2 < 1e-6:
            continue
        cos_a = max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (l1 * l2)))
        angle_deg = math.degrees(math.acos(cos_a))
        nearest_ortho = min(abs(angle_deg - 90.0), abs(angle_deg - 180.0), abs(angle_deg))
        vertex_devs.append(nearest_ortho)

    area_m2 = abs(area_2) * 0.5
    isoperimetric = (4.0 * math.pi * area_m2) / (perimeter * perimeter) if perimeter > 1e-6 else 0.0
    mean_v_dev = sum(vertex_devs) / len(vertex_devs) if vertex_devs else 45.0
    max_v_dev = max(vertex_devs) if vertex_devs else 45.0
    ortho_vertices = sum(1 for d in vertex_devs if d <= ORTHO_TOLERANCE_DEG)
    ortho_ratio = ortho_vertices / len(vertex_devs) if vertex_devs else 0.0
    manhattan_edges = sum(1 for d in edge_devs if d <= ORTHO_TOLERANCE_DEG)
    manhattan_ratio = manhattan_edges / len(edge_devs) if edge_devs else 0.0

    # Combined score in [0, 1]: 0.55 * angle accuracy + 0.30 * Manhattan edge alignment + 0.15 * loop closure
    angle_acc = max(0.0, 1.0 - (mean_v_dev / 45.0))
    closure_bonus = 1.0 if loop_closure_verified else 0.0
    ortho_score = max(0.0, min(1.0, 0.55 * angle_acc + 0.30 * manhattan_ratio + 0.15 * closure_bonus))

    return {
        "vertex_count": n,
        "mean_angle_error_deg": round(mean_v_dev, 2),
        "max_angle_error_deg": round(max_v_dev, 2),
        "orthogonal_edge_ratio": round(ortho_ratio, 4),
        "manhattan_edge_ratio": round(manhattan_ratio, 4),
        "orthogonality_score": round(ortho_score, 4),
        "polygon_area_m2": round(area_m2, 2),
        "perimeter_m": round(perimeter, 2),
        "isoperimetric_quotient": round(isoperimetric, 4),
        "loop_closure_verified": bool(loop_closure_verified),
    }


def _collect_entity_ids(topology: Dict[str, Any]) -> Tuple[set, set]:
    anchors = {
        str(a.get("anchor_id")).strip()
        for a in (topology.get("static_anchors") or [])
        if a.get("anchor_id")
    }
    dynamics = {
        str(d.get("object_id")).strip()
        for d in (topology.get("dynamic_objects") or [])
        if d.get("object_id")
    }
    return anchors, dynamics


def _normalize_relation_tuple(rel: Dict[str, Any]) -> Optional[Tuple[str, str, str]]:
    subj = str(rel.get("source") or rel.get("subject") or "").strip().lower()
    pred = str(rel.get("relation") or rel.get("predicate") or "").strip().lower()
    obj = str(rel.get("target") or rel.get("object") or "").strip().lower()
    if not subj or not obj:
        return None
    return (subj, pred, obj)


def evaluate_scene_graph_f1(
    topology: Dict[str, Any],
    locations: List[Dict[str, Any]],
    *,
    is_polar_baseline: bool = False,
    ground_truth_topology: Optional[Dict[str, Any]] = None,
    ground_truth_locations: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    anchors, dynamics = _collect_entity_ids(topology)
    all_entities = anchors | dynamics
    kp_ids = {
        str(kp.get("keypoint_id")).strip()
        for kp in (topology.get("seam_keypoints") or [])
        if kp.get("keypoint_id")
    }
    valid_refs = {x.lower() for x in (all_entities | kp_ids)}

    loc_map = {
        str(loc.get("object_id")).strip(): loc
        for loc in locations
        if loc.get("object_id")
    }

    # 1. Seam loop-closure coverage across 8 clockwise pairs [i, (i+1)%8]
    expected_pairs = {(i, (i + 1) % 8) for i in range(8)}
    observed_pairs = set()
    for kp in topology.get("seam_keypoints") or []:
        pair = kp.get("adjacent_pair")
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            try:
                observed_pairs.add((int(pair[0]) % 8, int(pair[1]) % 8))
            except Exception:
                pass
    seam_recall = len(observed_pairs & expected_pairs) / 8.0
    seam_precision = len(observed_pairs & expected_pairs) / max(len(observed_pairs), 1)
    seam_f1 = _safe_f1(seam_precision, seam_recall)

    # 2. If caller supplies external Ground Truth, compute exact GT Precision / Recall / F1 & IoU@0.5
    if ground_truth_topology is not None:
        gt_anchors, gt_dynamics = _collect_entity_ids(ground_truth_topology)
        gt_entities = {e.lower() for e in (gt_anchors | gt_dynamics)}
        pred_entities = {e.lower() for e in all_entities}

        tp_ent = len(pred_entities & gt_entities)
        ent_p = tp_ent / max(len(pred_entities), 1) if pred_entities else 0.0
        ent_r = tp_ent / max(len(gt_entities), 1) if gt_entities else 0.0
        grounding_f1 = _safe_f1(ent_p, ent_r)

        gt_rels = {
            t
            for r in (ground_truth_topology.get("spatial_relations") or [])
            if (t := _normalize_relation_tuple(r)) is not None
        }
        pred_rels = (
            set()
            if is_polar_baseline
            else {
                t
                for r in (topology.get("spatial_relations") or [])
                if (t := _normalize_relation_tuple(r)) is not None
            }
        )
        tp_rel = len(pred_rels & gt_rels)
        rel_p = tp_rel / max(len(pred_rels), 1) if pred_rels else 0.0
        rel_r = tp_rel / max(len(gt_rels), 1) if gt_rels else 0.0
        relation_f1 = _safe_f1(rel_p, rel_r)

        gt_locs = ground_truth_locations or derive_default_locations(ground_truth_topology)
        gt_loc_map = {str(l.get("object_id")).strip().lower(): l for l in gt_locs if l.get("object_id")}
        pred_loc_lower = {k.lower(): v for k, v in loc_map.items()}
        iou_scores: List[float] = []
        iou_hits = 0
        for oid, gbox in gt_loc_map.items():
            pbox = pred_loc_lower.get(oid)
            if pbox:
                iou = _bbox_iou(pbox, gbox)
                iou_scores.append(iou)
                if iou >= 0.5:
                    iou_hits += 1
        mean_iou = sum(iou_scores) / len(iou_scores) if iou_scores else 0.0
        bbox_recall_50 = iou_hits / max(len(gt_loc_map), 1) if gt_loc_map else 0.0
        bbox_prec_50 = iou_hits / max(len(pred_loc_lower), 1) if pred_loc_lower else 0.0
        bbox_f1_50 = _safe_f1(bbox_prec_50, bbox_recall_50)

        composite = 0.35 * grounding_f1 + 0.30 * relation_f1 + 0.20 * seam_f1 + 0.15 * bbox_f1_50
        return {
            "evaluation_mode": "external_ground_truth",
            "entity_count": len(all_entities),
            "grounded_count": len(loc_map),
            "relation_count": len(pred_rels),
            "anchor_grounding_precision": round(ent_p, 4),
            "anchor_grounding_recall": round(ent_r, 4),
            "anchor_grounding_f1": round(grounding_f1, 4),
            "relation_integrity_f1": round(relation_f1, 4),
            "seam_closure_f1": round(seam_f1, 4),
            "mean_bbox_iou": round(mean_iou, 4),
            "bbox_f1_at_50": round(bbox_f1_50, 4),
            "composite_graph_f1": round(composite, 4),
        }

    # 3. Deterministic structural self-consistency evaluation (no external GT required)
    grounded_valid = sum(1 for oid in all_entities if oid in loc_map)
    ent_recall = grounded_valid / max(len(all_entities), 1) if all_entities else 0.0
    ent_precision = grounded_valid / max(len(loc_map), 1) if loc_map else 0.0
    grounding_f1 = _safe_f1(ent_precision, ent_recall)

    # Polar-only baseline does not include refined spatial_relations edges
    relations = [] if is_polar_baseline else (topology.get("spatial_relations") or [])
    valid_rel_count = 0
    for r in relations:
        subj = str(r.get("source") or r.get("subject") or "").strip().lower()
        obj = str(r.get("target") or r.get("object") or "").strip().lower()
        if subj in valid_refs and obj in valid_refs:
            valid_rel_count += 1
    expected_rel_floor = max(len(relations), max(1, len(all_entities) // 2))
    rel_precision = valid_rel_count / max(len(relations), 1) if relations else 0.0
    rel_recall = valid_rel_count / expected_rel_floor if relations else 0.0
    relation_f1 = _safe_f1(rel_precision, rel_recall)

    composite = 0.45 * grounding_f1 + 0.30 * relation_f1 + 0.25 * seam_f1
    return {
        "evaluation_mode": "structural_consistency",
        "entity_count": len(all_entities),
        "grounded_count": grounded_valid,
        "relation_count": len(relations),
        "anchor_grounding_precision": round(ent_precision, 4),
        "anchor_grounding_recall": round(ent_recall, 4),
        "anchor_grounding_f1": round(grounding_f1, 4),
        "relation_integrity_f1": round(relation_f1, 4),
        "seam_closure_f1": round(seam_f1, 4),
        "mean_bbox_iou": None,
        "bbox_f1_at_50": None,
        "composite_graph_f1": round(composite, 4),
    }


def evaluate_nav2_clearance(
    node_name: str,
    topology: Dict[str, Any],
    locations: List[Dict[str, Any]],
    poly_pct: List[List[float]],
    width_m: float,
    depth_m: float,
    robot_radius_m: float = DEFAULT_ROBOT_RADIUS_M,
) -> Dict[str, Any]:
    r = max(0.05, min(1.5, float(robot_radius_m)))
    mission = generate_ros2_mission(node_name, topology, locations)
    waypoints = mission.get("waypoints") or []
    wall_pts = _pct_to_metric_poly(poly_pct, width_m, depth_m)

    # Convert percentage bboxes to metric AABBs in room frame
    boxes: List[Dict[str, Any]] = []
    for loc in locations:
        oid = str(loc.get("object_id") or "")
        if not oid:
            continue
        ymin = float(loc.get("ymin", 0.0)) * 0.01 * depth_m
        ymax = float(loc.get("ymax", 0.0)) * 0.01 * depth_m
        xmin = float(loc.get("xmin", 0.0)) * 0.01 * width_m
        xmax = float(loc.get("xmax", 0.0)) * 0.01 * width_m
        boxes.append({
            "id": oid,
            "xmin": min(xmin, xmax),
            "xmax": max(xmin, xmax),
            "ymin": min(ymin, ymax),
            "ymax": max(ymin, ymax),
            "cx": (xmin + xmax) * 0.5,
            "cy": (ymin + ymax) * 0.5,
        })

    room_center_x, room_center_y = width_m * 0.5, depth_m * 0.5
    per_waypoint: List[Dict[str, Any]] = []
    obs_clearances: List[float] = []
    wall_clearances: List[float] = []
    safe_count = 0
    path_length_m = 0.0
    prev_xy: Optional[Tuple[float, float]] = None

    for wp in waypoints:
        oid = str(wp.get("object_id") or "")
        # Use metric room-scaled centroid matching the room envelope
        match_box = next((b for b in boxes if b["id"] == oid), None)
        if match_box is None:
            pos = (wp.get("pose") or {}).get("position") or {}
            px = float(pos.get("x", 5.0)) * (width_m / 10.0)
            py = float(pos.get("y", 5.0)) * (depth_m / 10.0)
        else:
            # Stand-off approach point 0.55m toward room center from box center
            vx = room_center_x - match_box["cx"]
            vy = room_center_y - match_box["cy"]
            vlen = math.hypot(vx, vy)
            half_extent = max(match_box["xmax"] - match_box["xmin"], match_box["ymax"] - match_box["ymin"]) * 0.5
            standoff = min(vlen, half_extent + r + 0.15) if vlen > 1e-4 else 0.0
            px = match_box["cx"] + (vx / vlen) * standoff if vlen > 1e-4 else match_box["cx"]
            py = match_box["cy"] + (vy / vlen) * standoff if vlen > 1e-4 else match_box["cy"]

        if prev_xy is not None:
            path_length_m += math.hypot(px - prev_xy[0], py - prev_xy[1])
        prev_xy = (px, py)

        # Nearest OTHER obstacle clearance
        best_obs_d = float("inf")
        nearest_obs = "none"
        for b in boxes:
            if b["id"] == oid:
                continue
            d = _point_to_box_clearance(px, py, b["xmin"], b["ymin"], b["xmax"], b["ymax"])
            if d < best_obs_d:
                best_obs_d = d
                nearest_obs = b["id"]
        if not math.isfinite(best_obs_d):
            best_obs_d = max(width_m, depth_m) * 0.5

        # Nearest polygon wall clearance
        best_wall_d = float("inf")
        if len(wall_pts) >= 2:
            for i in range(len(wall_pts)):
                x1, y1 = wall_pts[i]
                x2, y2 = wall_pts[(i + 1) % len(wall_pts)]
                dw = _point_to_segment_distance(px, py, x1, y1, x2, y2)
                if dw < best_wall_d:
                    best_wall_d = dw
        if not math.isfinite(best_wall_d):
            best_wall_d = 0.0

        effective_clearance = min(best_obs_d, best_wall_d)
        obs_clearances.append(best_obs_d)
        wall_clearances.append(best_wall_d)

        if effective_clearance < r:
            wp_status = "COLLISION"
        elif effective_clearance < r * 1.5:
            wp_status = "TIGHT"
            safe_count += 1
        else:
            wp_status = "SAFE"
            safe_count += 1

        per_waypoint.append({
            "object_id": oid,
            "x_m": round(px, 2),
            "y_m": round(py, 2),
            "obstacle_clearance_m": round(best_obs_d, 3),
            "wall_clearance_m": round(best_wall_d, 3),
            "effective_clearance_m": round(effective_clearance, 3),
            "nearest_obstacle": nearest_obs,
            "status": wp_status,
        })

    total_wp = len(per_waypoint)
    min_obs = min(obs_clearances) if obs_clearances else 0.0
    mean_obs = sum(obs_clearances) / len(obs_clearances) if obs_clearances else 0.0
    min_wall = min(wall_clearances) if wall_clearances else 0.0
    collision_free_ratio = safe_count / total_wp if total_wp > 0 else 1.0

    direct_span = 0.0
    if len(per_waypoint) >= 2:
        direct_span = math.hypot(
            per_waypoint[-1]["x_m"] - per_waypoint[0]["x_m"],
            per_waypoint[-1]["y_m"] - per_waypoint[0]["y_m"],
        )
    straightness = (direct_span / path_length_m) if path_length_m > 1e-4 else 1.0

    return {
        "robot_radius_m": round(r, 3),
        "total_waypoint_count": total_wp,
        "safe_waypoint_count": safe_count,
        "collision_free_ratio": round(collision_free_ratio, 4),
        "min_obstacle_clearance_m": round(min_obs, 3),
        "mean_obstacle_clearance_m": round(mean_obs, 3),
        "min_wall_clearance_m": round(min_wall, 3),
        "path_length_m": round(path_length_m, 2),
        "direct_ratio": round(straightness, 4),
        "waypoints": per_waypoint,
    }


def evaluate_spatial_benchmark(
    node_name: str,
    topology: Dict[str, Any],
    locations: Optional[List[Dict[str, Any]]] = None,
    *,
    workspace_id: str = "default",
    robot_radius_m: float = DEFAULT_ROBOT_RADIUS_M,
    ground_truth_topology: Optional[Dict[str, Any]] = None,
    ground_truth_locations: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run deterministic Paper #5 benchmark comparing CAD Polar baseline vs Text-Bridge v5."""
    active_locs = locations if locations else derive_default_locations(topology)
    width_m, depth_m, height_m = _parse_room_dims_m(topology)
    loop_verified = bool((topology.get("loop_closure") or {}).get("closure_verified", False))

    # Active Text-Bridge pipeline polygon & metrics
    tb_poly = compute_polygon_from_keypoints(topology)
    tb_ortho = evaluate_wall_orthogonality(tb_poly, width_m, depth_m, loop_verified)
    tb_graph = evaluate_scene_graph_f1(
        topology,
        active_locs,
        is_polar_baseline=False,
        ground_truth_topology=ground_truth_topology,
        ground_truth_locations=ground_truth_locations,
    )
    tb_nav = evaluate_nav2_clearance(
        node_name, topology, active_locs, tb_poly, width_m, depth_m, robot_radius_m
    )

    # Step 1.5 unrefined polar seam-keypoint baseline (for ablation comparison)
    polar_poly = _polar_baseline_polygon(topology)
    polar_ortho = evaluate_wall_orthogonality(polar_poly, width_m, depth_m, False)
    polar_graph = evaluate_scene_graph_f1(
        topology,
        active_locs,
        is_polar_baseline=True,
        ground_truth_topology=ground_truth_topology,
        ground_truth_locations=ground_truth_locations,
    )
    polar_nav = evaluate_nav2_clearance(
        node_name, topology, active_locs, polar_poly, width_m, depth_m, robot_radius_m
    )

    return {
        "schema_version": "spatial_os.benchmark.v1",
        "node_name": node_name,
        "workspace_id": workspace_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "metric_room_envelope_m": {
            "width_m": round(width_m, 2),
            "depth_m": round(depth_m, 2),
            "ceiling_height_m": round(height_m, 2),
        },
        "evaluation_mode": tb_graph["evaluation_mode"],
        "robot_radius_m": round(max(0.05, min(1.5, float(robot_radius_m))), 3),
        "active_pipeline": "text_bridge_v5",
        "wall_orthogonality": tb_ortho,
        "scene_graph_f1": tb_graph,
        "nav2_clearance": tb_nav,
        "pipelines": {
            "cad_polar_only": {
                "label": "CAD Polar Only (Step 1.5 Baseline)",
                "orthogonality_score": polar_ortho["orthogonality_score"],
                "mean_angle_error_deg": polar_ortho["mean_angle_error_deg"],
                "manhattan_edge_ratio": polar_ortho["manhattan_edge_ratio"],
                "composite_graph_f1": polar_graph["composite_graph_f1"],
                "anchor_grounding_f1": polar_graph["anchor_grounding_f1"],
                "relation_integrity_f1": polar_graph["relation_integrity_f1"],
                "seam_closure_f1": polar_graph["seam_closure_f1"],
                "min_obstacle_clearance_m": polar_nav["min_obstacle_clearance_m"],
                "min_wall_clearance_m": polar_nav["min_wall_clearance_m"],
                "collision_free_ratio": polar_nav["collision_free_ratio"],
            },
            "text_bridge_v5": {
                "label": "Text-Bridge v5 (RGB -> Scene Graph -> CAD Text -> Blueprint)",
                "orthogonality_score": tb_ortho["orthogonality_score"],
                "mean_angle_error_deg": tb_ortho["mean_angle_error_deg"],
                "manhattan_edge_ratio": tb_ortho["manhattan_edge_ratio"],
                "composite_graph_f1": tb_graph["composite_graph_f1"],
                "anchor_grounding_f1": tb_graph["anchor_grounding_f1"],
                "relation_integrity_f1": tb_graph["relation_integrity_f1"],
                "seam_closure_f1": tb_graph["seam_closure_f1"],
                "min_obstacle_clearance_m": tb_nav["min_obstacle_clearance_m"],
                "min_wall_clearance_m": tb_nav["min_wall_clearance_m"],
                "collision_free_ratio": tb_nav["collision_free_ratio"],
            },
        },
        "deltas": {
            "orthogonality_score_delta": round(
                tb_ortho["orthogonality_score"] - polar_ortho["orthogonality_score"], 4
            ),
            "mean_angle_error_deg_delta": round(
                tb_ortho["mean_angle_error_deg"] - polar_ortho["mean_angle_error_deg"], 2
            ),
            "composite_graph_f1_delta": round(
                tb_graph["composite_graph_f1"] - polar_graph["composite_graph_f1"], 4
            ),
            "min_wall_clearance_m_delta": round(
                tb_nav["min_wall_clearance_m"] - polar_nav["min_wall_clearance_m"], 3
            ),
            "collision_free_ratio_delta": round(
                tb_nav["collision_free_ratio"] - polar_nav["collision_free_ratio"], 4
            ),
        },
    }


def benchmark_report_to_csv(report: Dict[str, Any]) -> str:
    """Serialize benchmark summary + per-waypoint Nav2 clearances to reproducible CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "section",
        "pipeline_or_waypoint",
        "metric",
        "value",
        "unit_or_status",
        "node_name",
        "evaluation_mode",
        "robot_radius_m",
    ])
    node = report.get("node_name", "")
    mode = report.get("evaluation_mode", "")
    rr = report.get("robot_radius_m", DEFAULT_ROBOT_RADIUS_M)

    for pipe_key, pipe in (report.get("pipelines") or {}).items():
        for metric_key in (
            "orthogonality_score",
            "mean_angle_error_deg",
            "manhattan_edge_ratio",
            "composite_graph_f1",
            "anchor_grounding_f1",
            "relation_integrity_f1",
            "seam_closure_f1",
            "min_obstacle_clearance_m",
            "min_wall_clearance_m",
            "collision_free_ratio",
        ):
            unit = "deg" if "deg" in metric_key else ("m" if "_m" in metric_key else "ratio")
            writer.writerow(["pipeline", pipe_key, metric_key, pipe.get(metric_key), unit, node, mode, rr])

    for k, v in (report.get("deltas") or {}).items():
        unit = "deg" if "deg" in k else ("m" if "_m" in k else "ratio")
        writer.writerow(["delta", "text_bridge_vs_polar", k, v, unit, node, mode, rr])

    for wp in (report.get("nav2_clearance") or {}).get("waypoints") or []:
        writer.writerow([
            "nav2_waypoint",
            wp.get("object_id"),
            "effective_clearance_m",
            wp.get("effective_clearance_m"),
            wp.get("status"),
            node,
            mode,
            rr,
        ])

    return buf.getvalue()
