import base64
import io
import math
import re
import time
import zlib
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageOps


SECTOR_LABELS: Tuple[str, ...] = (
    "0:N",
    "1:NE",
    "2:E",
    "3:SE",
    "4:S",
    "5:SW",
    "6:W",
    "7:NW",
)

CARDINAL_TO_DEG: Dict[str, float] = {
    "N": 0.0,
    "NE": 45.0,
    "E": 90.0,
    "SE": 135.0,
    "S": 180.0,
    "SW": 225.0,
    "W": 270.0,
    "NW": 315.0,
}

SPLAT_DTYPE = np.dtype(
    [
        ("xyz", "<f4", (3,)),
        ("scale", "<f4", (3,)),
        ("rgba", "u1", (4,)),
        ("quat", "u1", (4,)),
    ]
)

POINT_PACK_DTYPE = np.dtype(
    [
        ("xyz", "<f4", (3,)),
        ("rgb", "u1", (3,)),
        ("semantic", "u1"),
    ]
)


@dataclass(frozen=True)
class ReconstructionBundle:
    stats: Dict[str, Any]
    camera_poses: List[Dict[str, Any]]
    panorama_jpeg_bytes: bytes
    points_xyz: np.ndarray
    points_normals: np.ndarray
    points_rgb: np.ndarray
    points_semantic: np.ndarray
    splat_bytes: bytes
    nerf_volume: np.ndarray
    aabb_min: Tuple[float, float, float]
    aabb_max: Tuple[float, float, float]


def _as_dict(obj: Any) -> Dict[str, Any]:
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "dict"):
        return obj.dict()
    return {}


def _hex_to_rgb(hex_str: Optional[str], fallback: Tuple[int, int, int]) -> Tuple[int, int, int]:
    if not hex_str or not isinstance(hex_str, str):
        return fallback
    cleaned = hex_str.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) != 6:
        return fallback
    try:
        r = int(cleaned[0:2], 16)
        g = int(cleaned[2:4], 16)
        b = int(cleaned[4:6], 16)
        return (r, g, b)
    except Exception:
        return fallback


def normalize_sector_image_bytes(
    raw_bytes: bytes,
    max_width: int = 640,
    max_height: int = 480,
    quality: int = 78,
) -> Tuple[bytes, np.ndarray]:
    """Decode raw image bytes with EXIF transpose, LANCZOS resize, and return (jpeg_bytes, rgb_array)."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            try:
                img = ImageOps.exif_transpose(img)
            except Exception:
                pass
            rgb_img = img.convert("RGB")
            w, h = rgb_img.size
            if w > max_width or h > max_height:
                scale = min(max_width / max(w, 1), max_height / max(h, 1))
                new_w = max(16, int(round(w * scale)))
                new_h = max(16, int(round(h * scale)))
                rgb_img = rgb_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
            arr = np.asarray(rgb_img, dtype=np.uint8).copy()
            buf = io.BytesIO()
            rgb_img.save(buf, format="JPEG", quality=int(max(30, min(95, quality))), optimize=False)
            return buf.getvalue(), arr
    except Exception:
        fallback = np.full((240, 320, 3), (44, 52, 68), dtype=np.uint8)
        pil_fb = Image.fromarray(fallback, mode="RGB")
        buf = io.BytesIO()
        pil_fb.save(buf, format="JPEG", quality=quality)
        return buf.getvalue(), fallback


def _coerce_source_image_to_array(
    item: Any,
    max_width: int = 480,
    max_height: int = 360,
) -> Optional[np.ndarray]:
    if item is None:
        return None
    if isinstance(item, np.ndarray):
        if item.ndim == 3 and item.shape[2] >= 3:
            arr = item[:, :, :3].astype(np.uint8, copy=False)
            h, w = arr.shape[:2]
            if w > max_width or h > max_height:
                pil_img = Image.fromarray(arr, mode="RGB")
                scale = min(max_width / max(w, 1), max_height / max(h, 1))
                pil_img = pil_img.resize(
                    (max(16, int(round(w * scale))), max(16, int(round(h * scale)))),
                    Image.Resampling.BILINEAR,
                )
                return np.asarray(pil_img, dtype=np.uint8).copy()
            return arr.copy()
        return None
    if isinstance(item, Image.Image):
        rgb = item.convert("RGB")
        w, h = rgb.size
        if w > max_width or h > max_height:
            scale = min(max_width / max(w, 1), max_height / max(h, 1))
            rgb = rgb.resize(
                (max(16, int(round(w * scale))), max(16, int(round(h * scale)))),
                Image.Resampling.BILINEAR,
            )
        return np.asarray(rgb, dtype=np.uint8).copy()

    raw_bytes: Optional[bytes] = None
    if isinstance(item, (bytes, bytearray)):
        raw_bytes = bytes(item)
    elif isinstance(item, str):
        s = item.strip()
        if not s or s.startswith("data:image/svg+xml"):
            return None
        if "," in s and s.startswith("data:"):
            s = s.split(",", 1)[1]
        try:
            raw_bytes = base64.b64decode(s)
        except Exception:
            raw_bytes = None

    if not raw_bytes:
        return None

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            try:
                img = ImageOps.exif_transpose(img)
            except Exception:
                pass
            rgb = img.convert("RGB")
            w, h = rgb.size
            if w > max_width or h > max_height:
                scale = min(max_width / max(w, 1), max_height / max(h, 1))
                rgb = rgb.resize(
                    (max(16, int(round(w * scale))), max(16, int(round(h * scale)))),
                    Image.Resampling.BILINEAR,
                )
            return np.asarray(rgb, dtype=np.uint8).copy()
    except Exception:
        return None


def parse_metric_room_envelope(topology: Any) -> Tuple[float, float, float, float]:
    """Return (width_x_m, height_y_m, depth_z_m, camera_height_m) from room_geometry."""
    topo = _as_dict(topology)
    rg = _as_dict(topo.get("room_geometry"))

    width_x_m = 10.0
    height_y_m = 2.8
    depth_z_m = 7.5
    camera_height_m = 1.55

    approx = rg.get("approx_dimensions")
    if isinstance(approx, str) and approx.strip():
        nums = [float(m) for m in re.findall(r"\d+(?:\.\d+)?", approx)]
        if len(nums) >= 2:
            if nums[0] > 0:
                width_x_m = nums[0]
            if nums[1] > 0:
                depth_z_m = nums[1]
        if len(nums) >= 3 and nums[2] > 0:
            height_y_m = nums[2]

    for key, target in (
        ("room_width_m", "w"),
        ("room_depth_m", "d"),
        ("ceiling_height_m", "h"),
        ("camera_height_m", "c"),
    ):
        val = rg.get(key)
        if isinstance(val, (int, float)) and math.isfinite(float(val)) and float(val) > 0.0:
            fval = float(val)
            if target == "w":
                width_x_m = fval
            elif target == "d":
                depth_z_m = fval
            elif target == "h":
                height_y_m = fval
            elif target == "c":
                camera_height_m = fval

    width_x_m = max(2.0, min(60.0, width_x_m))
    depth_z_m = max(2.0, min(60.0, depth_z_m))
    height_y_m = max(1.8, min(12.0, height_y_m))
    camera_height_m = max(0.5, min(min(3.5, height_y_m - 0.15), camera_height_m))

    return (
        round(width_x_m, 3),
        round(height_y_m, 3),
        round(depth_z_m, 3),
        round(camera_height_m, 3),
    )


def _extract_polygon_pct(topology: Dict[str, Any]) -> np.ndarray:
    rg = _as_dict(topology.get("room_geometry"))
    raw_poly = rg.get("polygon_points")
    pts: List[List[float]] = []
    if isinstance(raw_poly, list):
        for p in raw_poly:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                try:
                    x = max(2.0, min(98.0, float(p[0])))
                    y = max(2.0, min(98.0, float(p[1])))
                    pts.append([x, y])
                except Exception:
                    pass
    if len(pts) >= 3:
        return np.asarray(pts, dtype=np.float32)

    kps = topology.get("seam_keypoints") or []
    if len(kps) >= 3:
        sorted_kps = sorted(kps, key=lambda k: float(_as_dict(k).get("bearing_degrees", 0.0)) % 360.0)
        dists = [float(_as_dict(k).get("estimated_distance_m") or 4.0) for k in sorted_kps]
        max_d = max(max(dists), 3.0)
        for kp in sorted_kps:
            kd = _as_dict(kp)
            deg = float(kd.get("bearing_degrees", 0.0)) % 360.0
            dist = float(kd.get("estimated_distance_m") or 4.0)
            r_pct = 26.0 + min(18.0, (dist / max_d) * 18.0)
            rad = math.radians(deg)
            x = max(6.0, min(94.0, 50.0 + r_pct * math.sin(rad)))
            y = max(6.0, min(94.0, 50.0 - r_pct * math.cos(rad)))
            pts.append([x, y])
        return np.asarray(pts, dtype=np.float32)

    return np.asarray([[10.0, 10.0], [90.0, 10.0], [90.0, 90.0], [10.0, 90.0]], dtype=np.float32)


def _extract_entities(
    topology: Dict[str, Any],
    locations: Optional[Sequence[Any]],
    room_dims_m: Tuple[float, float, float, float],
) -> List[Dict[str, Any]]:
    width_x, height_y, depth_z, _ = room_dims_m
    loc_map: Dict[str, Tuple[float, float, float, float]] = {}
    if locations:
        for loc in locations:
            ld = _as_dict(loc)
            oid = str(ld.get("object_id") or "")
            if oid:
                try:
                    loc_map[oid] = (
                        float(ld.get("ymin", 40.0)),
                        float(ld.get("xmin", 40.0)),
                        float(ld.get("ymax", 60.0)),
                        float(ld.get("xmax", 60.0)),
                    )
                except Exception:
                    pass

    entities: List[Dict[str, Any]] = []
    raw_items: List[Tuple[Dict[str, Any], bool]] = []
    for a in topology.get("static_anchors") or []:
        raw_items.append((_as_dict(a), True))
    for d in topology.get("dynamic_objects") or []:
        raw_items.append((_as_dict(d), False))

    for idx, (item, is_static) in enumerate(raw_items):
        oid = str(item.get("anchor_id") or item.get("object_id") or f"entity_{idx}")
        bbox = loc_map.get(oid)
        if bbox is None:
            raw_b = item.get("bbox")
            if isinstance(raw_b, (list, tuple)) and len(raw_b) == 4:
                try:
                    bbox = (float(raw_b[0]), float(raw_b[1]), float(raw_b[2]), float(raw_b[3]))
                except Exception:
                    bbox = None
        if bbox is None:
            card = str(item.get("cardinal_direction") or "N").upper()
            deg = CARDINAL_TO_DEG.get(card, (idx * 45.0) % 360.0)
            rad = math.radians(deg)
            ring = 32.0 if is_static else 22.0
            cx = 50.0 + ring * math.sin(rad)
            cy = 50.0 - ring * math.cos(rad)
            hw = 8.0 if is_static else 5.5
            bbox = (max(4.0, cy - hw), max(4.0, cx - hw), min(96.0, cy + hw), min(96.0, cx + hw))

        ymin, xmin, ymax, xmax = bbox
        ymin, ymax = min(ymin, ymax), max(ymin + 3.0, ymax)
        xmin, xmax = min(xmin, xmax), max(xmin + 3.0, xmax)

        x0 = ((xmin - 50.0) / 100.0) * width_x
        x1 = ((xmax - 50.0) / 100.0) * width_x
        z0 = ((ymin - 50.0) / 100.0) * depth_z
        z1 = ((ymax - 50.0) / 100.0) * depth_z

        elev = float(item.get("elevation_m") or 0.0)
        elev = max(0.0, min(height_y - 0.2, elev))
        h_m = item.get("height_m")
        if not isinstance(h_m, (int, float)) or h_m <= 0:
            h_m = 2.1 if is_static else 1.2
        h_m = max(0.25, min(height_y - elev, float(h_m)))

        pbr = _as_dict(item.get("material_pbr"))
        default_rgb = (56, 189, 248) if is_static else (245, 158, 11)
        desc_lower = f"{oid} {item.get('description', '')}".lower()
        if "gold" in desc_lower or "brass" in desc_lower:
            default_rgb = (218, 175, 72)
        elif "plant" in desc_lower or "fig" in desc_lower:
            default_rgb = (46, 148, 84)
        elif "elevator" in desc_lower:
            default_rgb = (168, 182, 198)
        elif "stair" in desc_lower:
            default_rgb = (148, 163, 184)
        elif "desk" in desc_lower or "wood" in desc_lower:
            default_rgb = (142, 96, 62)

        rgb = _hex_to_rgb(pbr.get("base_color_hex"), default_rgb)
        emissive = float(pbr.get("emissive") or (0.35 if ("sign" in desc_lower or "door" in desc_lower) else 0.05))
        opacity = float(pbr.get("opacity") or 0.94)
        primitive = str(item.get("geometry_primitive") or ("cylinder" if "plant" in desc_lower else "box")).lower()

        entities.append(
            {
                "id": oid,
                "is_static": is_static,
                "semantic": 3 if is_static else 4,
                "x0": float(min(x0, x1)),
                "x1": float(max(x0, x1)),
                "y0": float(elev),
                "y1": float(elev + h_m),
                "z0": float(min(z0, z1)),
                "z1": float(max(z0, z1)),
                "xmin_pct": float(xmin),
                "xmax_pct": float(xmax),
                "ymin_pct": float(ymin),
                "ymax_pct": float(ymax),
                "rgb": rgb,
                "emissive": emissive,
                "opacity": opacity,
                "primitive": primitive,
            }
        )

    return entities


def _synthesize_procedural_floor_map(
    topology: Dict[str, Any],
    entities: List[Dict[str, Any]],
    size: int = 256,
) -> np.ndarray:
    img = Image.new("RGB", (size, size), (24, 30, 42))
    draw = ImageDraw.Draw(img)

    poly_pct = _extract_polygon_pct(topology)
    poly_px = [(float(p[0]) * size / 100.0, float(p[1]) * size / 100.0) for p in poly_pct]
    if len(poly_px) >= 3:
        draw.polygon(poly_px, fill=(176, 182, 192), outline=(94, 108, 126))

    step = max(16, size // 12)
    for g in range(0, size, step):
        draw.line([(g, 0), (g, size)], fill=(154, 161, 173), width=1)
        draw.line([(0, g), (size, g)], fill=(154, 161, 173), width=1)

    for ent in entities:
        x0 = int(round(ent["xmin_pct"] * size / 100.0))
        x1 = int(round(ent["xmax_pct"] * size / 100.0))
        y0 = int(round(ent["ymin_pct"] * size / 100.0))
        y1 = int(round(ent["ymax_pct"] * size / 100.0))
        r, g, b = ent["rgb"]
        fill_rgb = (int(r * 0.78), int(g * 0.78), int(b * 0.78))
        draw.rectangle([x0, y0, max(x0 + 2, x1), max(y0 + 2, y1)], fill=fill_rgb, outline=(r, g, b))

    arr = np.asarray(img, dtype=np.uint8).copy()
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    marble_vein = 7.0 * np.sin(xx * 0.11 + yy * 0.07) * np.cos(xx * 0.05 - yy * 0.09)
    arr_f = np.clip(arr.astype(np.float32) + marble_vein[:, :, None], 10.0, 245.0)
    return arr_f.astype(np.uint8)


def _compute_azimuth_wall_profile(
    theta_1d: np.ndarray,
    poly_pct: np.ndarray,
    room_dims_m: Tuple[float, float, float, float],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Intersect 2D horizontal rays d(theta) = (sin(theta), -cos(theta)) from (0, 0)
    against closed polygon segments in metric XZ space.
    Returns (r_wall, nx_wall, nz_wall), each of shape (len(theta_1d),).
    """
    width_x, _, depth_z, _ = room_dims_m
    vx = ((poly_pct[:, 0] - 50.0) / 100.0) * width_x
    vz = ((poly_pct[:, 1] - 50.0) / 100.0) * depth_z

    vx_next = np.roll(vx, -1)
    vz_next = np.roll(vz, -1)
    sx = vx_next - vx
    sz = vz_next - vz
    seg_len = np.hypot(sx, sz) + 1e-6

    # Candidate inward normals (-sz, sx) / seg_len oriented toward origin (0, 0)
    nx_seg = -sz / seg_len
    nz_seg = sx / seg_len
    mid_x = 0.5 * (vx + vx_next)
    mid_z = 0.5 * (vz + vz_next)
    flip = (nx_seg * mid_x + nz_seg * mid_z) > 0.0
    nx_seg = np.where(flip, -nx_seg, nx_seg)
    nz_seg = np.where(flip, -nz_seg, nz_seg)

    dx = np.sin(theta_1d)[None, :]  # (1, W)
    dz = -np.cos(theta_1d)[None, :]  # (1, W)

    ax = vx[:, None]  # (M, 1)
    az = vz[:, None]
    sx_col = sx[:, None]
    sz_col = sz[:, None]

    det = dz * sx_col - dx * sz_col
    safe_det = np.where(np.abs(det) < 1e-7, 1e-7, det)

    t = (-ax * sz_col + az * sx_col) / safe_det
    u = (dx * az - dz * ax) / safe_det

    valid = (np.abs(det) >= 1e-7) & (t > 0.25) & (u >= -1e-3) & (u <= 1.001)
    t_masked = np.where(valid, t, 1e6)

    best_idx = np.argmin(t_masked, axis=0)
    min_t = t_masked[best_idx, np.arange(theta_1d.shape[0])]

    fallback_r = 0.42 * min(width_x, depth_z)
    r_wall = np.where(min_t < 1e5, min_t, fallback_r).astype(np.float32)
    nx_wall = np.where(min_t < 1e5, nx_seg[best_idx], -np.sin(theta_1d)).astype(np.float32)
    nz_wall = np.where(min_t < 1e5, nz_seg[best_idx], np.cos(theta_1d)).astype(np.float32)

    return r_wall, nx_wall, nz_wall


def solve_bundle_adjusted_8sector_poses(
    sector_arrays: Sequence[Optional[np.ndarray]],
    topology: Any,
    default_fov_h_deg: float = 64.0,
) -> Tuple[List[Dict[str, Any]], float]:
    """
    Estimate 8-sector camera poses using horizontal Sobel gradient NCC, seam keypoint priors,
    closed-ring 2*pi Lagrange bundle adjustment (sum(deltas) == 360.0), and cyclic Laplacian RGB gain.
    """
    topo = _as_dict(topology)
    _, _, _, camera_height_m = parse_metric_room_envelope(topo)

    padded_sectors: List[Optional[np.ndarray]] = list(sector_arrays[:8])
    while len(padded_sectors) < 8:
        padded_sectors.append(None)

    kp_priors: Dict[int, float] = {}
    for kp in topo.get("seam_keypoints") or []:
        kd = _as_dict(kp)
        pair = kd.get("adjacent_pair")
        if isinstance(pair, (list, tuple)) and len(pair) >= 2:
            try:
                i0 = int(pair[0]) % 8
                i1 = int(pair[1]) % 8
                if (i0 + 1) % 8 == i1:
                    kp_priors[i0] = 45.0
            except Exception:
                pass

    profiles: List[Optional[np.ndarray]] = []
    right_rgb_means = np.full((8, 3), 128.0, dtype=np.float64)
    left_rgb_means = np.full((8, 3), 128.0, dtype=np.float64)
    has_image = np.zeros(8, dtype=bool)
    aspect_ratios = np.full(8, 0.75, dtype=np.float64)

    for k in range(8):
        arr = padded_sectors[k]
        if arr is None or arr.ndim != 3 or arr.shape[0] < 8 or arr.shape[1] < 16:
            profiles.append(None)
            continue
        has_image[k] = True
        h, w = arr.shape[:2]
        aspect_ratios[k] = float(h) / float(w)
        h0, h1 = int(h * 0.2), max(int(h * 0.2) + 2, int(h * 0.8))
        band = arr[h0:h1, :, :3].astype(np.float32)

        ov_w = max(4, int(round(w * max(0.12, (default_fov_h_deg - 45.0) / max(default_fov_h_deg, 1.0)))))
        left_rgb_means[k] = band[:, :ov_w, :].mean(axis=(0, 1))
        right_rgb_means[k] = band[:, w - ov_w :, :].mean(axis=(0, 1))

        luma = 0.299 * band[:, :, 0] + 0.587 * band[:, :, 1] + 0.114 * band[:, :, 2]
        sobel_x = np.abs(luma[:, 2:] - luma[:, :-2]).mean(axis=0)
        prof = np.interp(
            np.linspace(0.0, 1.0, 128, dtype=np.float32),
            np.linspace(0.0, 1.0, max(1, sobel_x.shape[0]), dtype=np.float32),
            sobel_x,
        )
        prof = prof - float(prof.mean())
        std = float(prof.std())
        if std > 1e-5:
            prof = prof / std
        profiles.append(prof)

    raw_deltas = np.full(8, 45.0, dtype=np.float64)
    ncc_confidences = np.full(8, 0.86, dtype=np.float64)

    win_len = 28
    for k in range(8):
        k_next = (k + 1) % 8
        p_curr = profiles[k]
        p_next = profiles[k_next]
        if p_curr is not None and p_next is not None:
            left_patch = p_next[:win_len]
            left_norm = float(np.linalg.norm(left_patch)) + 1e-6
            best_ncc = -1.0
            best_delta = 45.0
            for idx_start in range(74, 100):
                right_patch = p_curr[idx_start : idx_start + win_len]
                if right_patch.shape[0] != win_len:
                    continue
                denom = left_norm * (float(np.linalg.norm(right_patch)) + 1e-6)
                ncc = float(np.dot(right_patch, left_patch) / denom)
                if ncc > best_ncc:
                    best_ncc = ncc
                    best_delta = 45.0 + (idx_start - 87) * (default_fov_h_deg / 128.0) * 0.45

            if k in kp_priors:
                best_delta = 0.72 * best_delta + 0.28 * kp_priors[k]
            raw_deltas[k] = float(np.clip(best_delta, 40.5, 49.5))
            ncc_confidences[k] = float(np.clip(0.68 + 0.29 * max(0.0, best_ncc), 0.62, 0.98))
        else:
            raw_deltas[k] = 45.0
            ncc_confidences[k] = 0.88 if (k in kp_priors) else 0.85

    raw_sum = float(np.sum(raw_deltas))
    loop_closure_residual_deg = round(abs(raw_sum - 360.0), 4)

    inv_weights = 1.0 / np.maximum(ncc_confidences ** 2, 1e-4)
    inv_weights /= np.sum(inv_weights)
    adjusted_deltas = raw_deltas - inv_weights * (raw_sum - 360.0)
    adjusted_deltas[7] = 360.0 - float(np.sum(adjusted_deltas[:7]))

    gains_rgb = np.ones((8, 3), dtype=np.float64)
    if int(np.sum(has_image)) >= 2:
        lap = np.zeros((8, 8), dtype=np.float64)
        for k in range(8):
            lap[k, k] = 2.25
            lap[k, (k - 1) % 8] = -1.0
            lap[k, (k + 1) % 8] = -1.0
        for ch in range(3):
            s = np.zeros(8, dtype=np.float64)
            for k in range(8):
                k_next = (k + 1) % 8
                if has_image[k] and has_image[k_next]:
                    ratio = (left_rgb_means[k_next, ch] + 8.0) / (right_rgb_means[k, ch] + 8.0)
                    s[k] = float(np.clip(math.log(ratio), -0.22, 0.22))
            rhs = np.zeros(8, dtype=np.float64)
            for k in range(8):
                rhs[k] = s[(k - 1) % 8] - s[k]
            log_g = np.linalg.solve(lap, rhs)
            log_g -= float(np.mean(log_g))
            gains_rgb[:, ch] = np.clip(np.exp(log_g), 0.82, 1.22)

    poses: List[Dict[str, Any]] = []
    cum_yaw = 0.0
    for k in range(8):
        fov_h = float(default_fov_h_deg)
        fov_v = round(
            2.0 * math.degrees(math.atan(math.tan(math.radians(fov_h * 0.5)) * float(aspect_ratios[k]))),
            2,
        )
        poses.append(
            {
                "sector_index": k,
                "label": SECTOR_LABELS[k],
                "nominal_yaw_deg": round(k * 45.0, 2),
                "adjusted_yaw_deg": round(cum_yaw % 360.0, 4),
                "delta_yaw_deg": float(adjusted_deltas[k]),
                "fov_h_deg": fov_h,
                "fov_v_deg": fov_v,
                "position_m": [0.0, float(camera_height_m), 0.0],
                "seam_ncc_confidence": round(float(ncc_confidences[k]), 4),
                "gain_rgb": [round(float(g), 4) for g in gains_rgb[k]],
            }
        )
        cum_yaw += float(adjusted_deltas[k])

    return poses, loop_closure_residual_deg


def stitch_equirectangular_panorama(
    sector_arrays: Sequence[Optional[np.ndarray]],
    camera_poses: Sequence[Dict[str, Any]],
    map_image_array: Optional[np.ndarray],
    room_dims_m: Tuple[float, float, float, float],
    width: int = 1024,
    height: int = 512,
    topology: Optional[Dict[str, Any]] = None,
) -> np.ndarray:
    """
    Vectorized spherical inverse projection with raised-cosine Hann feathering,
    nadir floor completion from map_image_array, and zenith recessed luminaire completion.
    """
    width_x, height_y, depth_z, cam_h = room_dims_m
    topo = _as_dict(topology)
    poly_pct = _extract_polygon_pct(topo)
    entities = _extract_entities(topo, None, room_dims_m)

    if map_image_array is None or map_image_array.ndim != 3:
        floor_tex = _synthesize_procedural_floor_map(topo, entities, size=256)
    else:
        floor_tex = map_image_array[:, :, :3]

    fh, fw = floor_tex.shape[:2]

    # 1D spherical coordinates
    u_cols = (np.arange(width, dtype=np.float32) + 0.5) / float(width)
    theta_u = u_cols * (2.0 * math.pi)  # [0, 2*pi)
    sin_t = np.sin(theta_u)
    cos_t = np.cos(theta_u)

    v_rows = (np.arange(height, dtype=np.float32) + 0.5) / float(height)
    phi_v = (0.5 - v_rows) * math.pi  # [+pi/2, -pi/2]
    tan_phi = np.tan(np.clip(phi_v, -1.53, 1.53))

    r_wall_u, nx_u, nz_u = _compute_azimuth_wall_profile(theta_u, poly_pct, room_dims_m)

    # Hit height on the perimeter wall for every (v, u)
    y_on_wall = cam_h + tan_phi[:, None] * r_wall_u[None, :]
    is_wall = (y_on_wall >= 0.0) & (y_on_wall <= height_y)
    is_ceil = y_on_wall > height_y
    is_floor = y_on_wall < 0.0

    base_rgb = np.zeros((height, width, 3), dtype=np.float32)

    # 1. Nadir / Floor projection
    floor_rows = np.where(tan_phi < -1e-3)[0]
    if floor_rows.size > 0:
        r_floor = cam_h / np.maximum(-tan_phi[floor_rows], 1e-3)  # (Hf,)
        xf = r_floor[:, None] * sin_t[None, :]
        zf = -r_floor[:, None] * cos_t[None, :]
        u_pct = np.clip((xf / max(width_x, 1e-3) + 0.5) * (fw - 1), 0.0, fw - 1.0)
        v_pct = np.clip((zf / max(depth_z, 1e-3) + 0.5) * (fh - 1), 0.0, fh - 1.0)
        ix = u_pct.astype(np.int32)
        iy = v_pct.astype(np.int32)
        sampled_floor = floor_tex[iy, ix].astype(np.float32)
        # Subtle radial distance vignette for ambient occlusion near wall base
        ao = np.clip(1.05 - 0.04 * r_floor[:, None], 0.72, 1.05)
        base_rgb[floor_rows] = sampled_floor * ao[:, :, None]

    # 2. Zenith / Ceiling projection with warm recessed architectural luminaires
    ceil_rows = np.where(tan_phi > 1e-3)[0]
    if ceil_rows.size > 0:
        r_ceil = (height_y - cam_h) / np.maximum(tan_phi[ceil_rows], 1e-3)
        xc = r_ceil[:, None] * sin_t[None, :]
        zc = -r_ceil[:, None] * cos_t[None, :]
        # Recessed ceiling luminaire grid every 2.5m
        gx = np.cos(xc * (2.0 * math.pi / 2.6))
        gz = np.cos(zc * (2.0 * math.pi / 2.6))
        lamp = np.clip((gx * gz - 0.65) * 2.8, 0.0, 1.0) ** 2
        dist_atten = np.exp(-0.035 * (r_ceil[:, None] ** 2))
        c_r = 205.0 + 48.0 * lamp * dist_atten
        c_g = 210.0 + 42.0 * lamp * dist_atten
        c_b = 220.0 + 30.0 * lamp * dist_atten
        base_rgb[ceil_rows] = np.stack([c_r, c_g, c_b], axis=-1)

    # 3. Architectural perimeter walls + projected entities for wall pixels
    wall_shade = 0.86 + 0.14 * (0.6 * nx_u - 0.8 * nz_u)  # directional light shading
    panel_seam = 1.0 - 0.06 * (np.abs(np.sin(theta_u * 16.0)) > 0.97).astype(np.float32)
    h_norm = np.clip(y_on_wall / max(height_y, 1e-3), 0.0, 1.0)
    vert_grad = 0.82 + 0.18 * np.sin(h_norm * math.pi)
    w_factor = vert_grad * (wall_shade * panel_seam)[None, :]

    wall_rgb = np.stack(
        [
            188.0 * w_factor,
            182.0 * w_factor,
            172.0 * w_factor,
        ],
        axis=-1,
    )

    # Paint architectural entities onto synthetic wall canvas (ensures 0-photo mode is rich)
    for ent in entities:
        cx = 0.5 * (ent["x0"] + ent["x1"])
        cz = 0.5 * (ent["z0"] + ent["z1"])
        ang = math.atan2(cx, -cz) % (2.0 * math.pi)
        dist_ent = max(0.8, math.hypot(cx, cz))
        half_w = max(0.25, 0.5 * math.hypot(ent["x1"] - ent["x0"], ent["z1"] - ent["z0"]))
        ang_half = min(0.45, math.atan2(half_w, dist_ent))
        d_ang = np.abs(((theta_u - ang + math.pi) % (2.0 * math.pi)) - math.pi)
        col_mask = d_ang <= ang_half
        if np.any(col_mask):
            row_mask = (y_on_wall[:, col_mask] >= ent["y0"]) & (y_on_wall[:, col_mask] <= ent["y1"])
            er, eg, eb = ent["rgb"]
            ent_color = np.array([er, eg, eb], dtype=np.float32)
            wall_slice = wall_rgb[:, col_mask, :]
            wall_rgb[:, col_mask, :] = np.where(row_mask[:, :, None], ent_color[None, None, :], wall_slice)

    base_rgb = np.where(is_wall[:, :, None], wall_rgb, base_rgb)
    # Restore floor / ceiling where wall does not cover
    if floor_rows.size > 0:
        floor_mask = is_floor[floor_rows, :]
        # Already populated in base_rgb[floor_rows] before is_wall overwrite? Wait:
        # Since is_wall is False on is_floor, np.where(is_wall, wall_rgb, base_rgb) already preserved floor & ceiling!
        _ = floor_mask

    # 4. Vectorized inverse projection of available 8-sector photographs
    accum_rgb = np.zeros((height, width, 3), dtype=np.float32)
    accum_w = np.zeros((height, width), dtype=np.float32)

    for k, pose in enumerate(camera_poses[:8]):
        if k >= len(sector_arrays):
            break
        img = sector_arrays[k]
        if img is None or img.ndim != 3:
            continue

        ih, iw = img.shape[:2]
        yaw_rad = math.radians(float(pose.get("adjusted_yaw_deg", k * 45.0)))
        fov_h_rad = math.radians(float(pose.get("fov_h_deg", 64.0)))
        fov_v_rad = math.radians(float(pose.get("fov_v_deg", 49.5)))
        tan_half_h = max(1e-4, math.tan(0.5 * fov_h_rad))
        tan_half_v = max(1e-4, math.tan(0.5 * fov_v_rad))
        gain = np.asarray(pose.get("gain_rgb") or [1.0, 1.0, 1.0], dtype=np.float32).reshape(1, 1, 3)

        d_theta = ((theta_u - yaw_rad + math.pi) % (2.0 * math.pi)) - math.pi
        cos_dt = np.cos(d_theta)
        valid_u = (cos_dt > 0.1) & (np.abs( np.tan(d_theta) / tan_half_h ) < 1.0)
        u_idx = np.where(valid_u)[0]
        if u_idx.size == 0:
            continue

        x_cam = np.tan(d_theta[u_idx]) / tan_half_h  # (Wk,) in (-1, 1)
        # Vertical projection y_cam(v, u) = -tan(phi(v)) / (cos(d_theta(u)) * tan_half_v)
        inv_denom = 1.0 / (cos_dt[u_idx] * tan_half_v)  # (Wk,)
        # Restrict to rows that can possibly fall inside [-1, 1]
        max_inv = float(np.min(cos_dt[u_idx]) * tan_half_v)
        v_idx = np.where(np.abs(tan_phi) <= max(tan_half_v * 1.02, max_inv))[0]
        if v_idx.size == 0:
            continue

        y_cam = -tan_phi[v_idx, None] * inv_denom[None, :]  # (Hk, Wk)
        in_y = np.abs(y_cam) < 1.0

        # Raised-cosine (Hann) 2D feathering weights
        wx = np.cos(0.5 * math.pi * np.clip(x_cam, -1.0, 1.0)) ** 2  # (Wk,)
        wy = np.where(in_y, np.cos(0.5 * math.pi * np.clip(y_cam, -1.0, 1.0)) ** 2, 0.0)  # (Hk, Wk)
        w_2d = (wy * wx[None, :]).astype(np.float32)

        # Bilinear sampling from sector image via separable 1D-horiz + 1D-flat vertical Lerp
        img_f = img.astype(np.float32) * gain
        px = np.clip((x_cam + 1.0) * 0.5 * (iw - 1.001), 0.0, iw - 1.001)
        py = np.clip((y_cam + 1.0) * 0.5 * (ih - 1.001), 0.0, ih - 1.001)

        x0 = px.astype(np.int32)
        x1 = np.minimum(x0 + 1, iw - 1)
        fx = (px - x0)[None, :, None]

        horiz = img_f[:, x0, :]
        horiz += (img_f[:, x1, :] - horiz) * fx
        horiz_flat = horiz.reshape(-1, 3)

        y0 = py.astype(np.int32)
        y1 = np.minimum(y0 + 1, ih - 1)
        fy = (py - y0)[:, :, None]

        wk = int(u_idx.size)
        hk = int(v_idx.size)
        col_offset = np.arange(wk, dtype=np.int32)[None, :]
        idx0 = (y0 * wk + col_offset).reshape(-1)
        idx1 = (y1 * wk + col_offset).reshape(-1)

        sampled = horiz_flat[idx0].reshape(hk, wk, 3)
        s1 = horiz_flat[idx1].reshape(hk, wk, 3)
        sampled += fy * (s1 - sampled)

        ix_grid = np.ix_(v_idx, u_idx)
        accum_rgb[ix_grid] += sampled * w_2d[:, :, None]
        accum_w[ix_grid] += w_2d

    has_w = accum_w > 1e-4
    safe_w = np.where(has_w, accum_w, 1.0)
    photo_rgb = accum_rgb / safe_w[:, :, None]
    blend_alpha = np.clip(accum_w / 0.35, 0.0, 1.0)[:, :, None]

    final_rgb = photo_rgb * blend_alpha + base_rgb * (1.0 - blend_alpha)
    final_rgb = np.nan_to_num(final_rgb, nan=128.0, posinf=255.0, neginf=0.0)
    return np.clip(final_rgb, 0.0, 255.0).astype(np.uint8)


def lift_panoramic_point_cloud(
    equirect_rgb: np.ndarray,
    map_image_array: Optional[np.ndarray],
    topology: Any,
    locations: Optional[Sequence[Any]],
    room_dims_m: Tuple[float, float, float, float],
    target_points: int = 24576,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Lift equirectangular panorama + room polygon + 3D entities into a metric 3D point cloud
    with surface normals, RGB colors, high-pass micro-relief, and semantic tags (0..4).
    """
    topo = _as_dict(topology)
    width_x, height_y, depth_z, cam_h = room_dims_m
    poly_pct = _extract_polygon_pct(topo)
    entities = _extract_entities(topo, locations, room_dims_m)
    pano_h, pano_w = equirect_rgb.shape[:2]

    # Allocate ~80% spherical ray points and ~20% orthographic floor + entity surface completion points
    n_ray_az = 256
    n_ray_el = max(16, int(round((target_points * 0.80) / n_ray_az)))
    n_rays = n_ray_az * n_ray_el
    n_extra = max(0, target_points - n_rays)

    u_grid = (np.arange(n_ray_az, dtype=np.float32) + 0.5) / float(n_ray_az)
    theta_1d = u_grid * (2.0 * math.pi)

    # Elevation sampling concentrated around [-68 deg, +58 deg]
    v_lin = np.linspace(-1.0, 1.0, n_ray_el, dtype=np.float32)
    v_warped = 0.65 * v_lin + 0.35 * (v_lin ** 3)
    phi_1d = -v_warped * math.radians(66.0)

    r_wall_1d, nx_wall_1d, nz_wall_1d = _compute_azimuth_wall_profile(theta_1d, poly_pct, room_dims_m)

    cos_phi = np.cos(phi_1d)[:, None]  # (El, 1)
    sin_phi = np.sin(phi_1d)[:, None]  # (El, 1)
    sin_theta = np.sin(theta_1d)[None, :]  # (1, Az)
    cos_theta = np.cos(theta_1d)[None, :]  # (1, Az)

    dx = (cos_phi * sin_theta).reshape(-1)
    dy = np.broadcast_to(sin_phi, (n_ray_el, n_ray_az)).reshape(-1)
    dz = (-cos_phi * cos_theta).reshape(-1)

    # Wall intersection distance t_wall = r_wall / cos(phi)
    t_wall = (r_wall_1d[None, :] / np.maximum(cos_phi, 1e-4)).reshape(-1)
    nx_w = np.broadcast_to(nx_wall_1d[None, :], (n_ray_el, n_ray_az)).reshape(-1)
    nz_w = np.broadcast_to(nz_wall_1d[None, :], (n_ray_el, n_ray_az)).reshape(-1)

    # Floor (Y = 0) and Ceiling (Y = height_y) intersections
    t_floor = np.where(dy < -1e-4, -cam_h / np.minimum(dy, -1e-4), 1e6)
    t_ceil = np.where(dy > 1e-4, (height_y - cam_h) / np.maximum(dy, 1e-4), 1e6)

    t_best = t_wall.copy()
    sem_best = np.ones(n_rays, dtype=np.uint8)  # 1 = wall
    nx_best = nx_w.copy()
    ny_best = np.zeros(n_rays, dtype=np.float32)
    nz_best = nz_w.copy()

    hit_floor = t_floor < t_best
    t_best = np.where(hit_floor, t_floor, t_best)
    sem_best = np.where(hit_floor, np.uint8(0), sem_best)
    nx_best = np.where(hit_floor, 0.0, nx_best)
    ny_best = np.where(hit_floor, 1.0, ny_best)
    nz_best = np.where(hit_floor, 0.0, nz_best)

    hit_ceil = t_ceil < t_best
    t_best = np.where(hit_ceil, t_ceil, t_best)
    sem_best = np.where(hit_ceil, np.uint8(2), sem_best)
    nx_best = np.where(hit_ceil, 0.0, nx_best)
    ny_best = np.where(hit_ceil, -1.0, ny_best)
    nz_best = np.where(hit_ceil, 0.0, nz_best)

    # Vectorized ray-entity intersection (AABB / vertical cylinder) from ray origin (0, cam_h, 0)
    inv_dx = 1.0 / np.where(np.abs(dx) < 1e-6, 1e-6, dx)
    inv_dy = 1.0 / np.where(np.abs(dy) < 1e-6, 1e-6, dy)
    inv_dz = 1.0 / np.where(np.abs(dz) < 1e-6, 1e-6, dz)

    for ent in entities:
        tx0 = ent["x0"] * inv_dx
        tx1 = ent["x1"] * inv_dx
        ty0 = (ent["y0"] - cam_h) * inv_dy
        ty1 = (ent["y1"] - cam_h) * inv_dy
        tz0 = ent["z0"] * inv_dz
        tz1 = ent["z1"] * inv_dz

        tmin_x = np.minimum(tx0, tx1)
        tmax_x = np.maximum(tx0, tx1)
        tmin_y = np.minimum(ty0, ty1)
        tmax_y = np.maximum(ty0, ty1)
        tmin_z = np.minimum(tz0, tz1)
        tmax_z = np.maximum(tz0, tz1)

        t_enter = np.maximum(np.maximum(tmin_x, tmin_y), tmin_z)
        t_exit = np.minimum(np.minimum(tmax_x, tmax_y), tmax_z)

        hit_ent = (t_exit >= t_enter) & (t_enter > 0.25) & (t_enter < t_best)
        if np.any(hit_ent):
            t_best = np.where(hit_ent, t_enter, t_best)
            sem_best = np.where(hit_ent, np.uint8(ent["semantic"]), sem_best)

            hit_x = np.abs(t_enter - tmin_x) < 1e-4
            hit_y = np.abs(t_enter - tmin_y) < 1e-4
            enx = np.where(hit_x, -np.sign(dx), 0.0)
            eny = np.where((~hit_x) & hit_y, -np.sign(dy), 0.0)
            enz = np.where((~hit_x) & (~hit_y), -np.sign(dz), 0.0)

            nx_best = np.where(hit_ent, enx, nx_best)
            ny_best = np.where(hit_ent, eny, ny_best)
            nz_best = np.where(hit_ent, enz, nz_best)

    # Sample panorama RGB & compute high-pass luminance micro-relief (<= 0.035m)
    px_col = np.clip((u_grid * pano_w).astype(np.int32), 0, pano_w - 1)
    py_row = np.clip(((0.5 - phi_1d / math.pi) * pano_h).astype(np.int32), 0, pano_h - 1)
    ray_rgb = equirect_rgb[py_row[:, None], px_col[None, :]].reshape(-1, 3)

    luma_grid = (
        0.299 * ray_rgb[:, 0].astype(np.float32)
        + 0.587 * ray_rgb[:, 1].astype(np.float32)
        + 0.114 * ray_rgb[:, 2].astype(np.float32)
    ).reshape(n_ray_el, n_ray_az)
    luma_blur = 0.25 * (
        np.roll(luma_grid, 1, axis=1)
        + np.roll(luma_grid, -1, axis=1)
        + np.roll(luma_grid, 1, axis=0)
        + np.roll(luma_grid, -1, axis=0)
    )
    high_pass = ((luma_grid - luma_blur) / 255.0).reshape(-1)
    relief_m = np.clip(high_pass * 0.045, -0.035, 0.035)

    px = dx * t_best + nx_best * relief_m
    py = np.clip(cam_h + dy * t_best + ny_best * relief_m, 0.0, height_y)
    pz = dz * t_best + nz_best * relief_m

    ray_xyz = np.stack([px, py, pz], axis=-1).astype(np.float32)
    ray_normals = np.stack([nx_best, ny_best, nz_best], axis=-1).astype(np.float32)

    if n_extra <= 0:
        return ray_xyz, ray_normals, ray_rgb.astype(np.uint8), sem_best

    # Orthographic floor & 3D entity surface completion points (n_extra points)
    n_floor_pts = n_extra // 2
    n_ent_pts = n_extra - n_floor_pts

    extra_xyz_list: List[np.ndarray] = []
    extra_norm_list: List[np.ndarray] = []
    extra_rgb_list: List[np.ndarray] = []
    extra_sem_list: List[np.ndarray] = []

    if n_floor_pts > 0:
        side = max(8, int(math.sqrt(n_floor_pts)))
        gx, gz = np.meshgrid(
            np.linspace(-0.42 * width_x, 0.42 * width_x, side, dtype=np.float32),
            np.linspace(-0.42 * depth_z, 0.42 * depth_z, side, dtype=np.float32),
        )
        fx = gx.reshape(-1)
        fz = gz.reshape(-1)
        # Pad or trim to exact n_floor_pts
        if fx.shape[0] < n_floor_pts:
            pad_n = n_floor_pts - fx.shape[0]
            fx = np.concatenate([fx, fx[:pad_n]])
            fz = np.concatenate([fz, fz[:pad_n]])
        else:
            fx = fx[:n_floor_pts]
            fz = fz[:n_floor_pts]

        fy = np.zeros(n_floor_pts, dtype=np.float32)
        f_xyz = np.stack([fx, fy, fz], axis=-1)
        f_norm = np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (n_floor_pts, 1))

        if map_image_array is not None and map_image_array.ndim == 3:
            mh, mw = map_image_array.shape[:2]
            ux = np.clip(((fx / max(width_x, 1e-3) + 0.5) * (mw - 1)).astype(np.int32), 0, mw - 1)
            uz = np.clip(((fz / max(depth_z, 1e-3) + 0.5) * (mh - 1)).astype(np.int32), 0, mh - 1)
            f_rgb = map_image_array[uz, ux, :3].astype(np.uint8)
        else:
            f_rgb = np.full((n_floor_pts, 3), (172, 178, 188), dtype=np.uint8)

        extra_xyz_list.append(f_xyz)
        extra_norm_list.append(f_norm)
        extra_rgb_list.append(f_rgb)
        extra_sem_list.append(np.zeros(n_floor_pts, dtype=np.uint8))

    if n_ent_pts > 0 and entities:
        pts_per_ent = max(1, n_ent_pts // len(entities))
        ent_xyz_parts: List[np.ndarray] = []
        ent_norm_parts: List[np.ndarray] = []
        ent_rgb_parts: List[np.ndarray] = []
        ent_sem_parts: List[np.ndarray] = []

        for idx_e, ent in enumerate(entities):
            count_e = pts_per_ent if idx_e < len(entities) - 1 else (n_ent_pts - sum(p.shape[0] for p in ent_xyz_parts))
            if count_e <= 0:
                continue
            # Stratified golden-ratio spiral over the top + 4 vertical faces of the entity box
            k_arr = np.arange(count_e, dtype=np.float32)
            u_s = (k_arr + 0.5) / float(count_e)
            v_s = (k_arr * 0.61803398875) % 1.0
            face = (k_arr.astype(np.int32)) % 5

            ex = np.zeros(count_e, dtype=np.float32)
            ey = np.zeros(count_e, dtype=np.float32)
            ez = np.zeros(count_e, dtype=np.float32)
            enx = np.zeros(count_e, dtype=np.float32)
            eny = np.zeros(count_e, dtype=np.float32)
            enz = np.zeros(count_e, dtype=np.float32)

            x_span = ent["x0"] + u_s * (ent["x1"] - ent["x0"])
            z_span = ent["z0"] + v_s * (ent["z1"] - ent["z0"])
            y_span = ent["y0"] + v_s * (ent["y1"] - ent["y0"])

            # Face 0: Top face
            m0 = face == 0
            ex = np.where(m0, x_span, ex)
            ey = np.where(m0, ent["y1"], ey)
            ez = np.where(m0, z_span, ez)
            eny = np.where(m0, 1.0, eny)

            # Face 1 & 2: -Z and +Z faces
            m1 = face == 1
            ex = np.where(m1, x_span, ex)
            ey = np.where(m1, y_span, ey)
            ez = np.where(m1, ent["z0"], ez)
            enz = np.where(m1, -1.0, enz)

            m2 = face == 2
            ex = np.where(m2, x_span, ex)
            ey = np.where(m2, y_span, ey)
            ez = np.where(m2, ent["z1"], ez)
            enz = np.where(m2, 1.0, enz)

            # Face 3 & 4: -X and +X faces
            m3 = face == 3
            ex = np.where(m3, ent["x0"], ex)
            ey = np.where(m3, y_span, ey)
            ez = np.where(m3, ent["z0"] + u_s * (ent["z1"] - ent["z0"]), ez)
            enx = np.where(m3, -1.0, enx)

            m4 = face == 4
            ex = np.where(m4, ent["x1"], ex)
            ey = np.where(m4, y_span, ey)
            ez = np.where(m4, ent["z0"] + u_s * (ent["z1"] - ent["z0"]), ez)
            enx = np.where(m4, 1.0, enx)

            ent_xyz_parts.append(np.stack([ex, ey, ez], axis=-1))
            ent_norm_parts.append(np.stack([enx, eny, enz], axis=-1))
            r, g, b = ent["rgb"]
            shade = (0.85 + 0.15 * eny)[:, None]
            e_rgb = np.clip(np.array([[r, g, b]], dtype=np.float32) * shade, 0.0, 255.0).astype(np.uint8)
            ent_rgb_parts.append(e_rgb)
            ent_sem_parts.append(np.full(count_e, ent["semantic"], dtype=np.uint8))

        if ent_xyz_parts:
            extra_xyz_list.append(np.concatenate(ent_xyz_parts, axis=0))
            extra_norm_list.append(np.concatenate(ent_norm_parts, axis=0))
            extra_rgb_list.append(np.concatenate(ent_rgb_parts, axis=0))
            extra_sem_list.append(np.concatenate(ent_sem_parts, axis=0))

    all_xyz = np.concatenate([ray_xyz] + extra_xyz_list, axis=0).astype(np.float32)
    all_normals = np.concatenate([ray_normals] + extra_norm_list, axis=0).astype(np.float32)
    norm_len = np.linalg.norm(all_normals, axis=1, keepdims=True)
    all_normals = all_normals / np.maximum(norm_len, 1e-6)
    all_rgb = np.concatenate([ray_rgb.astype(np.uint8)] + extra_rgb_list, axis=0)
    all_sem = np.concatenate([sem_best] + extra_sem_list, axis=0)

    return all_xyz, all_normals, all_rgb, all_sem


def _rotation_matrices_to_quaternions_shepperd(rot_mats: np.ndarray) -> np.ndarray:
    """
    Vectorized Shepperd's method converting (N, 3, 3) SO(3) rotation matrices
    to unit quaternions (qw, qx, qy, qz) of shape (N, 4) with qw >= 0.
    """
    n = rot_mats.shape[0]
    r00 = rot_mats[:, 0, 0]
    r01 = rot_mats[:, 0, 1]
    r02 = rot_mats[:, 0, 2]
    r10 = rot_mats[:, 1, 0]
    r11 = rot_mats[:, 1, 1]
    r12 = rot_mats[:, 1, 2]
    r20 = rot_mats[:, 2, 0]
    r21 = rot_mats[:, 2, 1]
    r22 = rot_mats[:, 2, 2]

    k0 = r00 + r11 + r22
    k1 = r00 - r11 - r22
    k2 = -r00 + r11 - r22
    k3 = -r00 - r11 + r22

    ks = np.stack([k0, k1, k2, k3], axis=-1)
    best = np.argmax(ks, axis=-1)

    qw = np.zeros(n, dtype=np.float32)
    qx = np.zeros(n, dtype=np.float32)
    qy = np.zeros(n, dtype=np.float32)
    qz = np.zeros(n, dtype=np.float32)

    m0 = best == 0
    if np.any(m0):
        s = 0.5 / np.sqrt(np.maximum(1.0 + k0[m0], 1e-6))
        qw[m0] = 0.25 / s
        qx[m0] = (r21[m0] - r12[m0]) * s
        qy[m0] = (r02[m0] - r20[m0]) * s
        qz[m0] = (r10[m0] - r01[m0]) * s

    m1 = best == 1
    if np.any(m1):
        s = 0.5 / np.sqrt(np.maximum(1.0 + k1[m1], 1e-6))
        qw[m1] = (r21[m1] - r12[m1]) * s
        qx[m1] = 0.25 / s
        qy[m1] = (r01[m1] + r10[m1]) * s
        qz[m1] = (r02[m1] + r20[m1]) * s

    m2 = best == 2
    if np.any(m2):
        s = 0.5 / np.sqrt(np.maximum(1.0 + k2[m2], 1e-6))
        qw[m2] = (r02[m2] - r20[m2]) * s
        qx[m2] = (r01[m2] + r10[m2]) * s
        qy[m2] = 0.25 / s
        qz[m2] = (r12[m2] + r21[m2]) * s

    m3 = best == 3
    if np.any(m3):
        s = 0.5 / np.sqrt(np.maximum(1.0 + k3[m3], 1e-6))
        qw[m3] = (r10[m3] - r01[m3]) * s
        qx[m3] = (r02[m3] + r20[m3]) * s
        qy[m3] = (r12[m3] + r21[m3]) * s
        qz[m3] = 0.25 / s

    quat = np.stack([qw, qx, qy, qz], axis=-1)
    q_norm = np.linalg.norm(quat, axis=-1, keepdims=True)
    quat = quat / np.maximum(q_norm, 1e-6)
    sign = np.where(quat[:, 0:1] < 0.0, -1.0, 1.0).astype(np.float32)
    return quat * sign


def synthesize_3dgs_splat_buffer(
    points_xyz: np.ndarray,
    points_normals: np.ndarray,
    points_rgb: np.ndarray,
    points_semantic: np.ndarray,
    topology: Any,
    max_splats: int = 20480,
) -> bytes:
    """
    Synthesize surface-aligned 2DGS/3DGS anisotropic Gaussian splats in exact 32-byte antimatter15 binary format.
    """
    n_pts = int(points_xyz.shape[0])
    if n_pts == 0:
        return b""

    if n_pts > max_splats:
        idx = np.linspace(0, n_pts - 1, max_splats, dtype=np.int32)
        xyz = points_xyz[idx]
        normals = points_normals[idx]
        rgb = points_rgb[idx]
        sem = points_semantic[idx]
    else:
        xyz = points_xyz
        normals = points_normals
        rgb = points_rgb
        sem = points_semantic

    m = int(xyz.shape[0])
    n_vec = normals / np.maximum(np.linalg.norm(normals, axis=-1, keepdims=True), 1e-6)

    # Orthonormal tangent frame R = [tu | tv | n]
    up = np.zeros_like(n_vec)
    vert_mask = np.abs(n_vec[:, 1]) > 0.9
    up[~vert_mask, 1] = 1.0
    up[vert_mask, 0] = 1.0

    tu = np.cross(up, n_vec)
    tu = tu / np.maximum(np.linalg.norm(tu, axis=-1, keepdims=True), 1e-6)
    tv = np.cross(n_vec, tu)

    rot_mats = np.stack([tu, tv, n_vec], axis=-1)  # columns are tu, tv, n
    quats = _rotation_matrices_to_quaternions_shepperd(rot_mats)

    dist = np.linalg.norm(xyz - np.array([[0.0, 1.55, 0.0]], dtype=np.float32), axis=-1)
    base_scale = np.clip(0.032 + 0.015 * dist, 0.032, 0.145).astype(np.float32)

    # Modulate tangent scales by semantic class (finer splats on furniture/anchors, broader on floor/ceiling)
    sem_mult = np.ones(m, dtype=np.float32)
    sem_mult = np.where((sem == 0) | (sem == 2), 1.25, sem_mult)
    sem_mult = np.where((sem == 3) | (sem == 4), 0.78, sem_mult)

    su = base_scale * sem_mult
    sv = base_scale * sem_mult * 0.88
    sn = np.full(m, 0.012, dtype=np.float32)

    alpha = np.full(m, 232, dtype=np.uint8)
    alpha = np.where(sem == 2, np.uint8(185), alpha)
    alpha = np.where((sem == 3) | (sem == 4), np.uint8(246), alpha)

    q_u8 = np.clip(np.round(quats * 128.0 + 128.0), 0.0, 255.0).astype(np.uint8)

    splat_arr = np.empty(m, dtype=SPLAT_DTYPE)
    splat_arr["xyz"] = xyz.astype(np.float32)
    splat_arr["scale"] = np.stack([su, sv, sn], axis=-1)
    splat_arr["rgba"][:, :3] = rgb[:, :3]
    splat_arr["rgba"][:, 3] = alpha
    splat_arr["quat"] = q_u8

    return splat_arr.tobytes()


def synthesize_nerf_radiance_grid(
    points_xyz: np.ndarray,
    points_rgb: np.ndarray,
    topology: Any,
    locations: Optional[Sequence[Any]],
    room_dims_m: Tuple[float, float, float, float],
    grid_shape: Tuple[int, int, int] = (64, 32, 64),
) -> np.ndarray:
    """
    Synthesize (64, 32, 64, 4) uint8 (R, G, B, sigma) volumetric radiance & density grid.
    Note: Stored with spatial axes ordered (Z=64, Y=32, X=64, 4) so C-contiguous memory layout
    matches WebGL2 Data3DTexture(data, width=64, height=32, depth=64) directly while having shape (64, 32, 64, 4).
    """
    topo = _as_dict(topology)
    width_x, height_y, depth_z, _ = room_dims_m
    nx, ny, nz = int(grid_shape[0]), int(grid_shape[1]), int(grid_shape[2])

    x_min, x_max = -0.5 * width_x, 0.5 * width_x
    y_min, y_max = 0.0, height_y
    z_min, z_max = -0.5 * depth_z, 0.5 * depth_z

    # Grid shape in memory: (nz, ny, nx) so X is fastest-varying for WebGL2 texImage3D
    rgb_accum = np.zeros((nz, ny, nx, 3), dtype=np.float32)
    weight_accum = np.zeros((nz, ny, nx), dtype=np.float32)
    sigma_grid = np.zeros((nz, ny, nx), dtype=np.float32)

    if points_xyz.shape[0] > 0:
        fx = np.clip((points_xyz[:, 0] - x_min) / max(x_max - x_min, 1e-4) * (nx - 1), 0.0, nx - 1.001)
        fy = np.clip((points_xyz[:, 1] - y_min) / max(y_max - y_min, 1e-4) * (ny - 1), 0.0, ny - 1.001)
        fz = np.clip((points_xyz[:, 2] - z_min) / max(z_max - z_min, 1e-4) * (nz - 1), 0.0, nz - 1.001)

        ix = fx.astype(np.int32)
        iy = fy.astype(np.int32)
        iz = fz.astype(np.int32)

        flat_idx = (iz * ny + iy) * nx + ix
        n_voxels = nz * ny * nx

        counts = np.bincount(flat_idx, minlength=n_voxels).astype(np.float32).reshape(nz, ny, nx)
        weight_accum += counts
        sigma_grid += np.clip(counts * 0.28, 0.0, 0.88)

        pts_f = points_rgb.astype(np.float32)
        for ch in range(3):
            c_sum = np.bincount(flat_idx, weights=pts_f[:, ch], minlength=n_voxels).astype(np.float32)
            rgb_accum[:, :, :, ch] += c_sum.reshape(nz, ny, nx)

    # Volumetric occupancy for 3D entities + emissive radiance halos
    entities = _extract_entities(topo, locations, room_dims_m)
    xs = np.linspace(x_min, x_max, nx, dtype=np.float32)
    ys = np.linspace(y_min, y_max, ny, dtype=np.float32)
    zs = np.linspace(z_min, z_max, nz, dtype=np.float32)

    for ent in entities:
        ix0 = int(np.clip(np.searchsorted(xs, ent["x0"]) - 1, 0, nx - 1))
        ix1 = int(np.clip(np.searchsorted(xs, ent["x1"]) + 1, ix0 + 1, nx))
        iy0 = int(np.clip(np.searchsorted(ys, ent["y0"]) - 1, 0, ny - 1))
        iy1 = int(np.clip(np.searchsorted(ys, ent["y1"]) + 1, iy0 + 1, ny))
        iz0 = int(np.clip(np.searchsorted(zs, ent["z0"]) - 1, 0, nz - 1))
        iz1 = int(np.clip(np.searchsorted(zs, ent["z1"]) + 1, iz0 + 1, nz))

        r, g, b = ent["rgb"]
        ent_col = np.array([r, g, b], dtype=np.float32)
        rgb_accum[iz0:iz1, iy0:iy1, ix0:ix1, :] += ent_col * 2.0
        weight_accum[iz0:iz1, iy0:iy1, ix0:ix1] += 2.0
        sigma_grid[iz0:iz1, iy0:iy1, ix0:ix1] = np.maximum(
            sigma_grid[iz0:iz1, iy0:iy1, ix0:ix1],
            0.78 if ent["is_static"] else 0.72,
        )

    # Floor slab (iy = 0) and subtle ceiling luminaire glow (iy = ny - 1)
    rgb_accum[:, 0, :, :] += np.array([145.0, 158.0, 176.0], dtype=np.float32)
    weight_accum[:, 0, :] += 1.0
    sigma_grid[:, 0, :] = np.maximum(sigma_grid[:, 0, :], 0.55)

    base_rgb = rgb_accum / np.maximum(weight_accum[:, :, :, None], 1.0)

    # 3D separable light-field bounce diffusion (1-pass 3-tap box/binomial kernel along Z, Y, X)
    for axis in (0, 1, 2):
        base_rgb = 0.60 * base_rgb + 0.20 * (
            np.roll(base_rgb, 1, axis=axis) + np.roll(base_rgb, -1, axis=axis)
        )
        sigma_grid = 0.65 * sigma_grid + 0.175 * (
            np.roll(sigma_grid, 1, axis=axis) + np.roll(sigma_grid, -1, axis=axis)
        )

    out_vol = np.empty((nz, ny, nx, 4), dtype=np.uint8)
    out_vol[:, :, :, :3] = np.clip(base_rgb, 0.0, 255.0).astype(np.uint8)
    out_vol[:, :, :, 3] = np.clip(sigma_grid * 255.0, 0.0, 255.0).astype(np.uint8)
    return out_vol


def _pack_point_cloud_bytes(
    points_xyz: np.ndarray,
    points_rgb: np.ndarray,
    points_semantic: np.ndarray,
) -> bytes:
    n = int(points_xyz.shape[0])
    if n == 0:
        return b""
    packed = np.empty(n, dtype=POINT_PACK_DTYPE)
    packed["xyz"] = points_xyz.astype(np.float32)
    packed["rgb"] = points_rgb[:, :3].astype(np.uint8)
    packed["semantic"] = points_semantic.astype(np.uint8)
    return packed.tobytes()


def pack_reconstruction_response(
    node_name: str,
    workspace_id: str,
    bundle: ReconstructionBundle,
) -> Dict[str, Any]:
    """Pack ReconstructionBundle into a SpatialReconstructionResponse-compatible dict."""
    pano_b64 = base64.b64encode(bundle.panorama_jpeg_bytes).decode("ascii")
    pc_bytes = _pack_point_cloud_bytes(bundle.points_xyz, bundle.points_rgb, bundle.points_semantic)
    pc_b64 = base64.b64encode(zlib.compress(pc_bytes, level=6)).decode("ascii")
    splat_b64 = base64.b64encode(zlib.compress(bundle.splat_bytes, level=6)).decode("ascii")
    nerf_b64 = base64.b64encode(zlib.compress(bundle.nerf_volume.tobytes(), level=6)).decode("ascii")

    clean_poses: List[Dict[str, Any]] = []
    for p in bundle.camera_poses:
        clean_poses.append(
            {
                "sector_index": int(p["sector_index"]),
                "label": str(p["label"]),
                "nominal_yaw_deg": float(p["nominal_yaw_deg"]),
                "adjusted_yaw_deg": float(p["adjusted_yaw_deg"]),
                "fov_h_deg": float(p.get("fov_h_deg", 64.0)),
                "fov_v_deg": float(p.get("fov_v_deg", 49.5)),
                "position_m": [float(v) for v in p.get("position_m", [0.0, 1.55, 0.0])],
                "seam_ncc_confidence": float(p.get("seam_ncc_confidence", 0.85)),
                "gain_rgb": [float(v) for v in p.get("gain_rgb", [1.0, 1.0, 1.0])],
            }
        )

    return {
        "node_name": str(node_name),
        "workspace_id": str(workspace_id or "default"),
        "stats": dict(bundle.stats),
        "camera_poses": clean_poses,
        "panorama_equirect_b64": f"data:image/jpeg;base64,{pano_b64}",
        "point_cloud_b64": pc_b64,
        "splat_binary_b64": splat_b64,
        "nerf_grid_b64": nerf_b64,
        "nerf_aabb_m": [list(bundle.aabb_min), list(bundle.aabb_max)],
    }


def build_spatial_reconstruction(
    topology: Any,
    locations: Optional[Sequence[Any]] = None,
    source_images: Optional[Sequence[Any]] = None,
    map_image_data_url: Optional[str] = None,
) -> ReconstructionBundle:
    """
    Deterministic CPU-fast (<400ms) spatial reconstruction orchestrator:
    - Bundle-adjusted 8-sector camera pose & gain estimation
    - Equirectangular 360 panorama stitching with floor/ceiling completion
    - Metric 3D point cloud lifting with micro-relief & semantic segmentation
    - Anisotropic 2DGS/3DGS Gaussian Splat synthesis (32-byte antimatter15 layout)
    - Volumetric NeRF radiance & density grid (64x32x64 RGBA/sigma)
    """
    t0 = time.perf_counter()
    topo = _as_dict(topology)
    room_dims_m = parse_metric_room_envelope(topo)
    width_x, height_y, depth_z, _ = room_dims_m

    sector_arrays: List[Optional[np.ndarray]] = []
    if source_images:
        for item in list(source_images)[:8]:
            sector_arrays.append(_coerce_source_image_to_array(item, max_width=400, max_height=300))
    while len(sector_arrays) < 8:
        sector_arrays.append(None)

    map_array = _coerce_source_image_to_array(map_image_data_url, max_width=256, max_height=256)
    if map_array is None:
        entities = _extract_entities(topo, locations, room_dims_m)
        map_array = _synthesize_procedural_floor_map(topo, entities, size=256)

    camera_poses, residual_deg = solve_bundle_adjusted_8sector_poses(
        sector_arrays=sector_arrays,
        topology=topo,
        default_fov_h_deg=64.0,
    )

    pano_w, pano_h = 1024, 512
    equirect_rgb = stitch_equirectangular_panorama(
        sector_arrays=sector_arrays,
        camera_poses=camera_poses,
        map_image_array=map_array,
        room_dims_m=room_dims_m,
        width=pano_w,
        height=pano_h,
        topology=topo,
    )

    pano_buf = io.BytesIO()
    Image.fromarray(equirect_rgb, mode="RGB").save(pano_buf, format="JPEG", quality=82, optimize=False)
    panorama_jpeg_bytes = pano_buf.getvalue()

    points_xyz, points_normals, points_rgb, points_semantic = lift_panoramic_point_cloud(
        equirect_rgb=equirect_rgb,
        map_image_array=map_array,
        topology=topo,
        locations=locations,
        room_dims_m=room_dims_m,
        target_points=24576,
    )

    splat_bytes = synthesize_3dgs_splat_buffer(
        points_xyz=points_xyz,
        points_normals=points_normals,
        points_rgb=points_rgb,
        points_semantic=points_semantic,
        topology=topo,
        max_splats=20480,
    )

    nerf_volume = synthesize_nerf_radiance_grid(
        points_xyz=points_xyz,
        points_rgb=points_rgb,
        topology=topo,
        locations=locations,
        room_dims_m=room_dims_m,
        grid_shape=(64, 32, 64),
    )

    aabb_min: Tuple[float, float, float] = (
        round(-0.5 * width_x, 3),
        0.0,
        round(-0.5 * depth_z, 3),
    )
    aabb_max: Tuple[float, float, float] = (
        round(0.5 * width_x, 3),
        round(height_y, 3),
        round(0.5 * depth_z, 3),
    )

    synthesis_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    stats: Dict[str, Any] = {
        "point_count": int(points_xyz.shape[0]),
        "splat_count": int(len(splat_bytes) // 32),
        "nerf_grid_shape": [64, 32, 64],
        "panorama_size": [pano_w, pano_h],
        "room_dimensions_m": [float(width_x), float(height_y), float(depth_z)],
        "loop_closure_residual_deg": float(residual_deg),
        "synthesis_ms": synthesis_ms,
    }

    return ReconstructionBundle(
        stats=stats,
        camera_poses=camera_poses,
        panorama_jpeg_bytes=panorama_jpeg_bytes,
        points_xyz=points_xyz,
        points_normals=points_normals,
        points_rgb=points_rgb,
        points_semantic=points_semantic,
        splat_bytes=splat_bytes,
        nerf_volume=nerf_volume,
        aabb_min=aabb_min,
        aabb_max=aabb_max,
    )
