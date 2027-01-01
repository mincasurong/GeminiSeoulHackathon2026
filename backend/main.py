import os
import sys
import re
import hmac
import time
import asyncio
import logging
import base64
import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from typing import List, Dict, Any, Optional, Tuple

import networkx as nx
import uvicorn
from fastapi import Body, FastAPI, Request, UploadFile, File, Form, HTTPException, Query, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse

from models import (
    SpatialNode, ObjectLocation, UploadNodeResponse,
    ChatPayload, ChatResponse,
    QueryPayload, QueryPlannerResponse,
    EnginesResponse, EngineInfo,
    GraphResponse, GraphNode, GraphEdge,
    NodeImagesResponse, WorkspaceInfo, WorkspaceTierUpdatePayload,
    GoogleAuthVerifyPayload, UserProfileResponse, AdminUserTierUpdatePayload,
    BillingCheckoutPayload, BillingCheckoutResponse, BillingCreateOrderResponse,
    PaymentReceipt, EmailDeliveryStatus,
    BillingCancelPayload, BillingCancelResponse,
    B2BInquiryPayload, B2BInquiryResponse,
    SpatialReconstructionResponse,
)
from model_config import (
    USE_VERTEX_AI,
    VERTEX_PROJECT,
    VERTEX_LOCATION,
    MODEL_FLASH,
    THINKING_LEVEL_HIGH,
    resolve_engine_model,
)
from vla_service import VLAService
from reconstruction import (
    build_spatial_reconstruction,
    normalize_sector_image_bytes,
    pack_reconstruction_response,
)
from exporters import (
    generate_ply_point_cloud,
    generate_splat_binary,
    generate_nerf_grid_package,
)
from benchmarks import (
    DEFAULT_ROBOT_RADIUS_M,
    benchmark_report_to_csv,
    evaluate_spatial_benchmark,
)
from sample_scenes import get_sample_scene, list_sample_scene_summaries
from admin_mailer import send_admin_notification
from storage import (
    WorkspaceStore,
    DEFAULT_GOOGLE_CLIENT_ID,
    ALLOWED_GOOGLE_CLIENT_IDS,
    FIREBASE_WEB_API_KEY,
    OWNER_ADMIN_EMAIL,
    GCP_PROJECT_ID,
    FIRESTORE_COLLECTION,
    SESSION_COOKIE_NAME,
    is_admin_email,
    issue_session_token,
    verify_session_token,
    _sync_user_to_firestore,
    compute_polygon_from_keypoints,
    derive_default_locations,
    generate_parametric_svg,
    generate_parametric_svg_data_url,
    generate_dxf_blueprint,
    generate_ros2_mission,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("spatial_os_backend")

store = WorkspaceStore()

session_graph = nx.DiGraph()
node_data: Dict[str, Dict[str, Any]] = {}
node_images: Dict[str, List[Dict[str, str]]] = {}
node_map_images: Dict[str, str] = {}


def _sync_legacy_globals(workspace_id: str = "default") -> None:
    store.ensure_workspace(workspace_id)
    global session_graph, node_data, node_images, node_map_images
    session_graph = store.graphs[workspace_id]
    node_data = store.node_data[workspace_id]
    node_images = store.node_images[workspace_id]
    node_map_images = store.node_map_images[workspace_id]


_DEFAULT_SAMPLE_IMAGES_CACHE: Optional[List[Dict[str, str]]] = None


def _natural_sort_key(filename: str) -> List[Any]:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", filename)]


def _load_default_sample_images() -> List[Dict[str, str]]:
    global _DEFAULT_SAMPLE_IMAGES_CACHE
    if _DEFAULT_SAMPLE_IMAGES_CACHE is not None:
        return [dict(img) for img in _DEFAULT_SAMPLE_IMAGES_CACHE]

    candidate_dirs = [
        os.path.join(os.path.dirname(__file__), "out", "input_imgs"),
        os.path.join(os.path.dirname(__file__), "..", "frontend", "public", "input_imgs"),
        os.path.join(os.path.dirname(__file__), "public", "input_imgs"),
        os.path.join("frontend", "public", "input_imgs"),
        os.path.join(".", "out", "input_imgs"),
    ]
    loaded: List[Dict[str, str]] = []
    for img_dir in candidate_dirs:
        if not os.path.isdir(img_dir):
            continue
        try:
            jpg_files = sorted(
                (f for f in os.listdir(img_dir) if f.lower().endswith((".jpg", ".jpeg"))),
                key=_natural_sort_key,
            )
        except Exception as e:
            logger.warning(f"Could not list sample images in '{img_dir}': {e}")
            continue
        if not jpg_files:
            continue
        for fname in jpg_files[:8]:
            fpath = os.path.join(img_dir, fname)
            try:
                with open(fpath, "rb") as f:
                    raw_bytes = f.read()
                jpeg_bytes, _ = normalize_sector_image_bytes(
                    raw_bytes, max_width=640, max_height=480, quality=78
                )
                loaded.append({
                    "mime_type": "image/jpeg",
                    "data": base64.b64encode(jpeg_bytes).decode("ascii"),
                })
            except Exception as e:
                logger.warning(f"Could not normalize sample image '{fpath}': {e}")
        if loaded:
            break

    _DEFAULT_SAMPLE_IMAGES_CACHE = loaded
    return [dict(img) for img in loaded]


def _seed_default_sample_topology(workspace_id: str = "default") -> None:
    store.ensure_workspace(workspace_id)
    existing_nodes = store.node_data.get(workspace_id, {})
    default_node_name = "Building Elevator Lobby and Stairwell"
    if existing_nodes:
        existing_sample = existing_nodes.get(default_node_name)
        anchors = (existing_sample or {}).get("static_anchors") or []
        if not existing_sample or (anchors and anchors[0].get("bbox") and anchors[0].get("material_pbr")):
            if existing_sample and len(store.node_images.get(workspace_id, {}).get(default_node_name, [])) == 0:
                sample_images = _load_default_sample_images()
                if sample_images:
                    existing_locs = (
                        store.node_locations.get(workspace_id, {}).get(default_node_name)
                        or derive_default_locations(existing_sample)
                    )
                    existing_map = (
                        store.node_map_images.get(workspace_id, {}).get(default_node_name)
                        or "/default_blueprint.png"
                    )
                    existing_svg = (
                        store.node_parametric_svgs.get(workspace_id, {}).get(default_node_name)
                        or generate_parametric_svg_data_url(existing_sample, existing_locs)
                    )
                    store.save_node(
                        workspace_id=workspace_id,
                        node_name=default_node_name,
                        topology=existing_sample,
                        locations=existing_locs,
                        map_image=existing_map,
                        parametric_svg=existing_svg,
                        images=sample_images,
                        increment_scan=False,
                    )
            _sync_legacy_globals("default")
            return

    possible_paths = [
        os.path.join(os.path.dirname(__file__), "out", "topology.json"),
        os.path.join(os.path.dirname(__file__), "..", "frontend", "public", "topology.json"),
        os.path.join(os.path.dirname(__file__), "public", "topology.json"),
        "frontend/public/topology.json"
    ]
    for p in possible_paths:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    sample = json.load(f)
                node_name = sample.get("node_name", default_node_name)
                rg = sample.setdefault("room_geometry", {})
                rg.setdefault("flooring_material", "Polished grey marble tiles with subtle veining")
                rg.setdefault("wall_finish", "Light travertine stone panels with brushed steel & brass trim")
                if not rg.get("polygon_points"):
                    rg["polygon_points"] = compute_polygon_from_keypoints(sample)
                locs = derive_default_locations(sample)
                param_svg = generate_parametric_svg_data_url(sample, locs)
                default_map_img = "/default_blueprint.png"
                blueprint_candidates = [
                    os.path.join(os.path.dirname(__file__), "out", "default_blueprint.png"),
                    os.path.join(os.path.dirname(__file__), "..", "frontend", "public", "default_blueprint.png"),
                    "frontend/public/default_blueprint.png",
                ]
                for bp in blueprint_candidates:
                    if os.path.exists(bp):
                        try:
                            with open(bp, "rb") as bf:
                                b64_png = base64.b64encode(bf.read()).decode("utf-8")
                                default_map_img = f"data:image/png;base64,{b64_png}"
                            break
                        except Exception:
                            pass
                sample_images = _load_default_sample_images()
                store.save_node(
                    workspace_id=workspace_id,
                    node_name=node_name,
                    topology=sample,
                    locations=locs,
                    map_image=default_map_img,
                    parametric_svg=param_svg,
                    images=sample_images,
                    increment_scan=False,
                )
                _sync_legacy_globals("default")
                return
            except Exception as e:
                logger.warning(f"Could not load sample topology: {e}")


_original_handler = None


def _silence_connection_reset(loop, context):
    exc = context.get("exception")
    if isinstance(exc, ConnectionResetError) or (
        hasattr(exc, "winerror") and getattr(exc, "winerror", None) == 10054
    ):
        return
    if _original_handler:
        _original_handler(context)
    else:
        loop.default_exception_handler(context)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _original_handler
    if sys.platform == "win32":
        loop = asyncio.get_running_loop()
        _original_handler = getattr(loop, "_exception_handler", None)
        loop.set_exception_handler(_silence_connection_reset)

    _seed_default_sample_topology("default")
    yield


app = FastAPI(
    title="SPATIAL_OS Cloud Backend",
    version="4.0.0",
    description="Vision-Language-Action indoor spatial mapping, parametric CAD & ROS2 navigation API.",
    lifespan=lifespan
)

DEFAULT_CORS_ORIGINS = [
    "https://geminispace.mincasurong.com",
    "http://localhost:3000",
    "http://localhost:8080",
    "http://127.0.0.1:8080",
]
extra_cors_origins = [
    o.strip()
    for o in os.environ.get("CORS_ALLOWED_ORIGINS", "").split(",")
    if o.strip()
]
CORS_ALLOWED_ORIGINS = list(dict.fromkeys(DEFAULT_CORS_ORIGINS + extra_cors_origins))

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

MAX_UPLOAD_IMAGE_BYTES = 15 * 1024 * 1024
VLA_RATE_LIMIT_MAX_REQUESTS = int(os.environ.get("VLA_RATE_LIMIT_PER_MIN", "20"))
VLA_RATE_LIMIT_WINDOW_SECONDS = 60.0
_rate_limit_buckets: Dict[str, List[float]] = {}


def _check_vla_rate_limit(request: Request) -> None:
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        client_ip = forwarded_for.split(",")[0].strip()
    else:
        client_ip = (request.client.host if request.client else "unknown") or "unknown"

    now = time.time()
    cutoff = now - VLA_RATE_LIMIT_WINDOW_SECONDS
    timestamps = [ts for ts in _rate_limit_buckets.get(client_ip, []) if ts > cutoff]
    if len(timestamps) >= VLA_RATE_LIMIT_MAX_REQUESTS:
        _rate_limit_buckets[client_ip] = timestamps
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded ({VLA_RATE_LIMIT_MAX_REQUESTS} requests per minute). Please retry shortly.",
        )
    timestamps.append(now)
    _rate_limit_buckets[client_ip] = timestamps


def _extract_session_token(request: Request) -> Optional[str]:
    auth_header = request.headers.get("Authorization") or request.headers.get("authorization") or ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    x_token = request.headers.get("X-Session-Token") or request.headers.get("x-session-token")
    if x_token and x_token.strip():
        return x_token.strip()
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token and cookie_token.strip():
        return cookie_token.strip()
    return None


def _require_verified_session(request: Request) -> Dict[str, Any]:
    token = _extract_session_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required: missing session token.",
        )
    session = verify_session_token(token)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token.",
        )
    return session


def _require_admin_session(request: Request, claimed_admin_email: Optional[str] = None) -> Dict[str, Any]:
    session = _require_verified_session(request)
    if not session.get("is_admin") or not is_admin_email(session.get("email")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required.",
        )
    if claimed_admin_email:
        clean_claimed = claimed_admin_email.strip().lower()
        if clean_claimed and clean_claimed != session["email"].lower():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Session token does not match requested admin identity.",
            )
    return session


_seed_default_sample_topology("default")


CANONICAL_URL = os.environ.get("APP_URL", "https://geminispace.mincasurong.com")
BUY_ME_A_COFFEE_URL = os.environ.get(
    "BUYMEACOFFEE_URL", "https://buymeacoffee.com/mincasurong"
)


@app.get("/api/info", tags=["System"])
def read_root():
    return {
        "status": "ok",
        "service": "SPATIAL_OS Cloud Backend",
        "version": "4.0.0",
        "canonicalUrl": CANONICAL_URL,
        "buyMeACoffeeUrl": BUY_ME_A_COFFEE_URL,
        "active_nodes": len(session_graph.nodes())
    }


@app.get("/api/config", tags=["System"])
def get_runtime_config():
    return {
        "version": "4.0.0",
        "service": "SPATIAL_OS Cloud",
        "canonicalUrl": CANONICAL_URL,
        "buyMeACoffeeUrl": BUY_ME_A_COFFEE_URL,
        "monetizationModel": "buymeacoffee",
        "vertexai": USE_VERTEX_AI,
        "gcpProjectId": VERTEX_PROJECT,
        "gcpLocation": VERTEX_LOCATION,
        "defaultEngine": MODEL_FLASH,
        "thinkingLevel": THINKING_LEVEL_HIGH,
        "googleClientId": (
            os.environ.get("GOOGLE_CLIENT_ID")
            or os.environ.get("NEXT_PUBLIC_GOOGLE_CLIENT_ID")
            or DEFAULT_GOOGLE_CLIENT_ID
        ),
    }


def _fetch_json_url(url_or_req, timeout: float = 5.0) -> Optional[Dict[str, Any]]:
    with urllib.request.urlopen(url_or_req, timeout=timeout) as resp:
        if resp.status == 200:
            return json.loads(resp.read().decode("utf-8"))
    return None


async def _verify_oauth_identity(payload: GoogleAuthVerifyPayload) -> Tuple[str, str, Optional[str]]:
    verified_email = ""
    verified_name = ""
    verified_picture: Optional[str] = None

    if payload.firebaseIdToken:
        try:
            url = (
                "https://identitytoolkit.googleapis.com/v1/accounts:lookup?key="
                f"{urllib.parse.quote(FIREBASE_WEB_API_KEY)}"
            )
            req = urllib.request.Request(
                url,
                data=json.dumps({"idToken": payload.firebaseIdToken}).encode("utf-8"),
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            fb_info = await asyncio.to_thread(_fetch_json_url, req, 5.0)
            users = (fb_info or {}).get("users") or []
            if users and isinstance(users[0], dict):
                fb_user = users[0]
                verified_email = (fb_user.get("email") or "").strip()
                verified_name = (fb_user.get("displayName") or "").strip()
                verified_picture = fb_user.get("photoUrl") or None
        except Exception as e:
            logger.warning(f"Firebase ID token verification failed: {e}")

    if not verified_email and payload.idToken:
        token_info = None
        try:
            url = f"https://oauth2.googleapis.com/tokeninfo?id_token={urllib.parse.quote(payload.idToken)}"
            token_info = await asyncio.to_thread(_fetch_json_url, url, 5.0)
        except Exception as e:
            logger.warning(f"Google id_token verification fallback: {e}")

        if token_info:
            expected_client_id = (
                os.environ.get("GOOGLE_CLIENT_ID")
                or os.environ.get("NEXT_PUBLIC_GOOGLE_CLIENT_ID")
                or DEFAULT_GOOGLE_CLIENT_ID
            )
            token_aud = (token_info.get("aud") or "").strip()
            if token_aud not in (ALLOWED_GOOGLE_CLIENT_IDS | {expected_client_id}):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Google id_token audience (aud) does not match allowed client IDs.",
                )
            if token_info.get("email_verified") in ("false", False):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Google account email is not verified.",
                )
            verified_email = (token_info.get("email") or "").strip()
            verified_name = (token_info.get("name") or token_info.get("given_name") or "").strip()
            verified_picture = token_info.get("picture") or None

    if not verified_email and payload.accessToken:
        try:
            req = urllib.request.Request(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {payload.accessToken}"},
            )
            user_info = await asyncio.to_thread(_fetch_json_url, req, 5.0)
            if user_info:
                verified_email = (user_info.get("email") or "").strip()
                verified_name = (user_info.get("name") or user_info.get("given_name") or "").strip()
                verified_picture = user_info.get("picture") or None
        except Exception as e:
            logger.warning(f"Google access_token userinfo fallback: {e}")

    if not verified_email or "@" not in verified_email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Valid Google OAuth or Firebase ID token is required for authentication.",
        )

    return verified_email, verified_name, verified_picture


@app.post("/api/auth/google/verify", tags=["Authentication"])
async def verify_google_auth(payload: GoogleAuthVerifyPayload, response: Response):
    verified_email, verified_name, verified_picture = await _verify_oauth_identity(payload)

    user_record = store.upsert_user(
        email=verified_email,
        name=verified_name,
        avatar_url=verified_picture,
        sync_firestore=True,
    )
    ws_slug = user_record["workspace_id"]
    _seed_default_sample_topology(ws_slug)
    ws_info = store.get_workspace_info(ws_slug)

    session_token = issue_session_token(
        user_record["email"],
        is_admin=user_record["is_admin"],
        workspace_id=ws_slug,
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_token,
        httponly=True,
        samesite="lax",
        secure=bool(os.environ.get("K_SERVICE")),
        max_age=86400 * 7,
        path="/",
    )

    profile = UserProfileResponse(
        name=user_record["name"],
        email=user_record["email"],
        avatarUrl=user_record.get("avatarUrl"),
        loginProvider="google",
        loginTime=user_record["last_login"],
        workspace_id=ws_slug,
        role=user_record["role"],
        is_admin=user_record["is_admin"],
        login_count=user_record["login_count"],
        firestore_synced=bool(user_record.get("firestore_synced", False)),
    )

    logger.info(json.dumps({
        "severity": "INFO",
        "event": "USER_AUTHENTICATED",
        "userEmail": verified_email,
        "role": user_record["role"],
        "isAdmin": user_record["is_admin"],
        "workspaceId": ws_slug,
        "firestoreSynced": user_record.get("firestore_synced", False),
    }))

    return {
        "success": True,
        "session_token": session_token,
        "profile": profile.model_dump(),
        "workspace": ws_info,
    }


@app.get("/api/auth/session", tags=["Authentication"])
async def get_auth_session(request: Request):
    token = _extract_session_token(request)
    session = verify_session_token(token) if token else None
    if not session:
        return {"authenticated": False}

    email = session["email"]
    user_record = store.users.get(email.lower())
    if not user_record:
        user_record = store.upsert_user(email=email, sync_firestore=False)
    ws_slug = user_record["workspace_id"]
    _seed_default_sample_topology(ws_slug)
    ws_info = store.get_workspace_info(ws_slug)
    fresh_token = issue_session_token(
        user_record["email"],
        is_admin=user_record["is_admin"],
        workspace_id=ws_slug,
    )
    profile = UserProfileResponse(
        name=user_record["name"],
        email=user_record["email"],
        avatarUrl=user_record.get("avatarUrl"),
        loginProvider="google",
        loginTime=user_record["last_login"],
        workspace_id=ws_slug,
        role=user_record["role"],
        is_admin=user_record["is_admin"],
        login_count=user_record["login_count"],
        firestore_synced=bool(user_record.get("firestore_synced", False)),
    )
    return {
        "authenticated": True,
        "session_token": fresh_token,
        "profile": profile.model_dump(),
        "workspace": ws_info,
    }


@app.post("/api/auth/logout", tags=["Authentication"])
async def logout_auth(response: Response):
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"success": True}


@app.get("/api/admin/overview", tags=["Administration"])
async def get_admin_overview(
    request: Request,
    admin_email: Optional[str] = Query(None, description="Authenticated admin email"),
):
    session = _require_admin_session(request, admin_email)
    verified_admin_email = session["email"]
    users_list = store.list_users()
    all_nodes = []
    for ws_id, nodes_dict in store.node_data.items():
        for n_name, topo in nodes_dict.items():
            all_nodes.append({
                "workspace_id": ws_id,
                "node_name": n_name,
                "anchors_count": len(topo.get("static_anchors") or []),
                "objects_count": len(topo.get("dynamic_objects") or []),
                "keypoints_count": len(topo.get("seam_keypoints") or []),
            })
    return {
        "status": "ok",
        "admin_email": verified_admin_email,
        "database": {
            "provider": "Google Cloud Firestore + SQLite Mirror",
            "collection": FIRESTORE_COLLECTION,
            "region": os.environ.get("CLOUD_RUN_REGION", "asia-northeast1"),
        },
        "users": users_list,
        "nodes": all_nodes,
        "payments": store.payments[:50],
        "total_users": len(users_list),
        "total_nodes": len(all_nodes),
        "total_payments": len(store.payments),
    }


@app.post("/api/admin/user-tier", tags=["Administration"])
async def admin_update_user_tier(payload: AdminUserTierUpdatePayload, request: Request):
    _require_admin_session(request, payload.admin_email)
    ws_info = store.set_workspace_tier(payload.workspace_id, payload.tier)
    target_key = payload.target_email.strip().lower()
    if target_key in store.users:
        store.users[target_key]["tier"] = ws_info["tier"]
        _sync_user_to_firestore(store.users[target_key])
    return {
        "status": "success",
        "workspace": ws_info,
        "users": store.list_users(),
    }


@app.get("/health", tags=["System"])
@app.get("/healthz", tags=["System"])
@app.get("/api/health", tags=["System"])
def health_check():
    return {"status": "healthy", "nodes_count": len(session_graph.nodes())}


@app.get("/api/sample-scenes", tags=["Sample Showcase"])
def get_sample_scenes():
    return {"scenes": list_sample_scene_summaries()}


@app.post("/api/sample-scenes/{scene_id}/load", tags=["Sample Showcase"])
async def load_sample_scene(
    scene_id: str,
    workspace_id: str = Query("default"),
):
    scene = get_sample_scene(scene_id)
    if scene is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sample scene '{scene_id}' not found. Available: robotics-lab, smart-apartment, warehouse-aisle.",
        )
    _seed_default_sample_topology(workspace_id)
    topo = scene["topology"]
    node_name = topo["node_name"]
    locs = derive_default_locations(topo)
    param_svg = generate_parametric_svg_data_url(topo, locs)
    store.save_node(
        workspace_id=workspace_id,
        node_name=node_name,
        topology=topo,
        locations=locs,
        map_image=param_svg,
        parametric_svg=param_svg,
        images=[],
        increment_scan=False,
    )
    _sync_legacy_globals(workspace_id)
    return {
        "status": "loaded",
        "scene_id": scene["id"],
        "node_name": node_name,
        "workspace_id": workspace_id,
        "topology": topo,
        "locations": locs,
        "map_image": param_svg,
        "parametric_svg": param_svg,
    }


@app.get("/api/engines", response_model=EnginesResponse, tags=["Engines"])
async def get_engines():
    return EnginesResponse(
        engines=[
            EngineInfo(
                id="gemini-pro",
                name="Gemini Pro (Deep SLAM & Spatial Reasoning)",
                available=True,
                tier="pro",
                badge="PRO"
            ),
            EngineInfo(
                id="gemini-flash",
                name="Gemini Flash (High-Speed Multimodal VLA)",
                available=True,
                tier="free",
                badge="FLASH"
            ),
            EngineInfo(
                id="gemini",
                name="Gemini Pro + Flash Hybrid",
                available=True,
                tier="pro",
                badge="HYBRID"
            ),
        ]
    )


@app.get("/api/workspace", response_model=WorkspaceInfo, tags=["SaaS Workspace"])
async def get_workspace(workspace_id: str = Query("default")):
    _seed_default_sample_topology(workspace_id)
    return WorkspaceInfo(**store.get_workspace_info(workspace_id))


@app.post("/api/workspace/tier", response_model=WorkspaceInfo, tags=["SaaS Workspace"])
async def update_workspace_tier(payload: WorkspaceTierUpdatePayload, request: Request):
    _seed_default_sample_topology(payload.workspace_id)
    target_tier = payload.tier.strip().lower()
    if target_tier != "free":
        token = _extract_session_token(request)
        session = verify_session_token(token) if token else None
        if not session:
            if not is_admin_email(payload.user_email):
                raise HTTPException(
                    status_code=status.HTTP_402_PAYMENT_REQUIRED,
                    detail="Individual users can only use Free mode directly. Complete SaaS subscription checkout to upgrade to Pro or Enterprise."
                )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Valid session token required to upgrade workspace tier."
            )
        req_email = (payload.user_email or "").strip().lower()
        if req_email and req_email != session["email"].lower() and not session.get("is_admin"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Session token does not match requested user_email."
            )
        if not session.get("is_admin"):
            paid_for_ws = any(
                p.get("workspace_id") == payload.workspace_id and p.get("status") == "paid"
                for p in store.payments
            )
            if not paid_for_ws:
                raise HTTPException(
                    status_code=status.HTTP_402_PAYMENT_REQUIRED,
                    detail="Individual users can only use Free mode directly. Complete SaaS subscription checkout to upgrade to Pro or Enterprise."
                )
    return WorkspaceInfo(**store.set_workspace_tier(payload.workspace_id, target_tier))


@app.post(
    "/api/billing/create-order",
    response_model=BillingCreateOrderResponse,
    tags=["SaaS Billing & Checkout"],
)
async def create_billing_order(payload: BillingCheckoutPayload, request: Request):
    session = _require_verified_session(request)
    verified_email = session["email"]
    _seed_default_sample_topology(payload.workspace_id)
    try:
        receipt_dict = store.create_pending_order(
            workspace_id=payload.workspace_id,
            user_email=verified_email,
            tier=payload.tier,
            billing_cycle=payload.billing_cycle,
            payment_method=payload.payment_method,
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))

    ws_info = store.get_workspace_info(payload.workspace_id)
    subject = f"[GeminiSpace] Subscription Order ({receipt_dict['tier'].upper()}) - {verified_email}"
    text_body = (
        f"New GeminiSpace subscription upgrade request received.\n\n"
        f"Order ID: {receipt_dict['order_id']}\n"
        f"Subscriber Email: {verified_email}\n"
        f"Subscriber Name: {payload.user_name or 'N/A'}\n"
        f"Organization: {payload.organization_name or 'Individual'}\n"
        f"Workspace ID: {receipt_dict['workspace_id']}\n"
        f"Plan: {receipt_dict['plan_name']} ({receipt_dict['billing_cycle']})\n"
        f"Amount: {receipt_dict['amount_label']}\n"
        f"Status: pending (awaiting payment verification or Owner Admin approval)\n"
    )
    delivery = await asyncio.to_thread(
        send_admin_notification,
        notification_type="SUBSCRIPTION_ORDER",
        subject=subject,
        text_body=text_body,
        reply_to=verified_email,
        metadata={
            "order_id": receipt_dict["order_id"],
            "workspace_id": receipt_dict["workspace_id"],
            "user_email": verified_email,
            "tier": receipt_dict["tier"],
            "billing_cycle": receipt_dict["billing_cycle"],
            "amount_label": receipt_dict["amount_label"],
            "organization": payload.organization_name or "",
        },
    )
    return BillingCreateOrderResponse(
        status="pending_approval",
        receipt=PaymentReceipt(**receipt_dict),
        workspace=WorkspaceInfo(**ws_info),
        emailDelivery=EmailDeliveryStatus(**delivery),
        message=(
            f"Upgrade request ({receipt_dict['order_id']}) recorded. "
            + (
                f"Notification email delivered to {delivery['to']} via {delivery['provider']}."
                if delivery.get("sent")
                else f"Automatic email relay unavailable ({delivery['provider']}); please click the 1-click email button to notify {delivery['to']}."
            )
        ),
    )


@app.post("/api/billing/checkout", response_model=BillingCheckoutResponse, tags=["SaaS Billing & Checkout"])
async def create_billing_checkout(payload: BillingCheckoutPayload, request: Request):
    configured_secret = (os.environ.get("BILLING_WEBHOOK_SECRET") or "").strip()
    header_secret = (request.headers.get("x-webhook-secret") or "").strip()
    is_verified_webhook = bool(
        configured_secret
        and header_secret
        and hmac.compare_digest(configured_secret, header_secret)
    )
    if not is_verified_webhook:
        session = _require_verified_session(request)
        if not session.get("is_admin") or not is_admin_email(session.get("email")):
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=(
                    "Direct self-upgrade is disabled. Paid plans (Pro / Enterprise) require a verified "
                    "payment gateway webhook or Owner Admin approval."
                ),
            )
    _seed_default_sample_topology(payload.workspace_id)
    try:
        receipt_dict = store.process_subscription_payment(
            workspace_id=payload.workspace_id,
            user_email=payload.user_email,
            tier=payload.tier,
            billing_cycle=payload.billing_cycle,
            payment_method=payload.payment_method,
        )
        ws_info = store.get_workspace_info(payload.workspace_id)
        subject = f"[GeminiSpace] Confirmed Subscription ({receipt_dict['tier'].upper()}) - {receipt_dict['user_email']}"
        text_body = (
            f"GeminiSpace subscription payment confirmed.\n\n"
            f"Order ID: {receipt_dict['order_id']}\n"
            f"User Email: {receipt_dict['user_email']}\n"
            f"Workspace ID: {receipt_dict['workspace_id']}\n"
            f"Plan: {receipt_dict['plan_name']} ({receipt_dict['billing_cycle']})\n"
            f"Amount: {receipt_dict['amount_label']}\n"
            f"Status: paid\n"
        )
        delivery = await asyncio.to_thread(
            send_admin_notification,
            notification_type="SUBSCRIPTION_ORDER",
            subject=subject,
            text_body=text_body,
            reply_to=receipt_dict["user_email"],
            metadata={
                "order_id": receipt_dict["order_id"],
                "workspace_id": receipt_dict["workspace_id"],
                "user_email": receipt_dict["user_email"],
                "tier": receipt_dict["tier"],
                "billing_cycle": receipt_dict["billing_cycle"],
                "amount_label": receipt_dict["amount_label"],
                "status": "paid",
            },
        )
        return BillingCheckoutResponse(
            status="paid",
            receipt=PaymentReceipt(**receipt_dict),
            workspace=WorkspaceInfo(**ws_info),
            emailDelivery=EmailDeliveryStatus(**delivery),
            message=f"Subscription payment confirmed ({receipt_dict['amount_label']}). Upgraded to {ws_info['plan_name']}.",
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))


@app.post("/api/b2b/inquiry", response_model=B2BInquiryResponse, tags=["SaaS Billing & Checkout"])
@app.post("/api/billing/b2b-inquiry", response_model=B2BInquiryResponse, tags=["SaaS Billing & Checkout"])
async def submit_b2b_inquiry(payload: B2BInquiryPayload, request: Request):
    _check_vla_rate_limit(request)
    clean_email = (payload.email or "").strip()
    if not clean_email or "@" not in clean_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid business email address is required.",
        )
    if not (payload.organization or "").strip() or not (payload.message or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Organization name and inquiry message are required.",
        )

    rec = store.record_b2b_inquiry(
        workspace_id=payload.workspace_id,
        name=payload.name or clean_email.split("@")[0],
        email=clean_email,
        organization=payload.organization,
        team_size=payload.team_size,
        use_case=payload.use_case,
        message=payload.message,
    )
    subject = f"[GeminiSpace B2B Inquiry] {rec['organization']} ({rec['email']})"
    text_body = (
        f"New GeminiSpace Enterprise / B2B Inquiry.\n\n"
        f"Inquiry ID: {rec['inquiry_id']}\n"
        f"Name: {rec['name']}\n"
        f"Email: {rec['email']}\n"
        f"Organization: {rec['organization']}\n"
        f"Team Size: {rec['team_size'] or 'Not specified'}\n"
        f"Use Case: {rec['use_case'] or 'Not specified'}\n"
        f"Workspace ID: {rec['workspace_id']}\n\n"
        f"Message:\n{rec['message']}\n"
    )
    delivery = await asyncio.to_thread(
        send_admin_notification,
        notification_type="B2B_INQUIRY",
        subject=subject,
        text_body=text_body,
        reply_to=clean_email,
        metadata={
            "inquiry_id": rec["inquiry_id"],
            "name": rec["name"],
            "email": rec["email"],
            "organization": rec["organization"],
            "team_size": rec["team_size"] or "",
            "use_case": rec["use_case"] or "",
        },
    )
    return B2BInquiryResponse(
        status="received",
        inquiry_id=rec["inquiry_id"],
        emailDelivery=EmailDeliveryStatus(**delivery),
        message=(
            f"Enterprise inquiry ({rec['inquiry_id']}) sent to {delivery['to']} via {delivery['provider']}."
            if delivery.get("sent")
            else f"Enterprise inquiry ({rec['inquiry_id']}) logged; automatic email relay unavailable ({delivery['provider']}). Use the 1-click email button to send directly to {delivery['to']}."
        ),
    )


@app.get("/api/billing/history", tags=["SaaS Billing & Checkout"])
async def get_billing_history(workspace_id: str = Query("default")):
    payments = [p for p in store.payments if p.get("workspace_id") == workspace_id]
    return {"workspace_id": workspace_id, "payments": payments, "count": len(payments)}


@app.post("/api/billing/cancel", response_model=BillingCancelResponse, tags=["SaaS Billing & Checkout"])
async def cancel_billing_subscription(payload: BillingCancelPayload, request: Request):
    session = _require_verified_session(request)
    req_email = (payload.user_email or "").strip().lower()
    if not session.get("is_admin") and req_email and req_email != session["email"].lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Session token does not match subscription user_email.",
        )
    _seed_default_sample_topology(payload.workspace_id)
    res = store.cancel_subscription(
        workspace_id=payload.workspace_id,
        user_email=payload.user_email or session["email"],
        order_id=payload.order_id,
    )
    ws_info = res["workspace"]
    return BillingCancelResponse(
        status="canceled",
        canceled_order_id=res.get("canceled_order_id"),
        workspace=WorkspaceInfo(**ws_info),
        firestore_synced=bool(res.get("firestore_synced", False)),
        message="Subscription has been canceled and synced with your Google account. Workspace reverted to Starter B2C (Free).",
    )


async def _read_uploaded_images(images: List[UploadFile], workspace_id: str) -> List[Dict[str, str]]:
    ws_info = store.ensure_workspace(workspace_id)
    if ws_info["scans_used"] >= ws_info["scans_limit"]:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=f"Workspace '{workspace_id}' reached scan limit ({ws_info['scans_limit']}) on {ws_info['plan_name']}. Upgrade tier to continue."
        )
    result = []
    for img in images:
        content = await img.read(MAX_UPLOAD_IMAGE_BYTES + 1)
        if len(content) > MAX_UPLOAD_IMAGE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Uploaded image '{img.filename or 'image'}' exceeds the 15 MB maximum size limit.",
            )
        result.append({
            "mime_type": img.content_type or "image/jpeg",
            "data": base64.b64encode(content).decode("utf-8")
        })
    return result


async def _run_vla_pipeline(
    gemini_images: List[Dict[str, str]],
    node_name: str,
    engine: str,
    workspace_id: str,
):
    ws_info = store.ensure_workspace(workspace_id)
    resolved = resolve_engine_model(engine, MODEL_FLASH)
    effective_engine = "gemini" if engine == "gemini" else resolved
    if effective_engine not in ws_info["allowed_engines"] and effective_engine != "gemini":
        effective_engine = MODEL_FLASH

    yield {"step": 1, "status": "running", "label": "Step 1/3: Extracting SLAM keypoints & parametric topology..."}

    actual_name, topology = await asyncio.to_thread(
        VLAService.extract_topology,
        gemini_images,
        node_name,
        effective_engine,
    )
    rg = topology.setdefault("room_geometry", {})
    rg["polygon_points"] = compute_polygon_from_keypoints(topology)
    initial_locations = derive_default_locations(topology)
    parametric_svg = generate_parametric_svg_data_url(topology, initial_locations)

    yield {
        "step": 2,
        "status": "running",
        "node_name": actual_name,
        "parametric_svg": parametric_svg,
        "label": "Step 2/3: Synthesizing 2D floor plan via Text-Bridge...",
    }

    try:
        map_image = await asyncio.to_thread(
            VLAService.generate_birds_eye_view, gemini_images, topology
        )
    except Exception as e:
        logger.warning(f"[Step 2/3] Fallback to Parametric CAD SVG: {e}")
        map_image = parametric_svg

    yield {"step": 3, "status": "running", "label": "Step 3/3: Grounding metric bounding boxes..."}

    locations = initial_locations
    if map_image.startswith("data:image/png") or map_image.startswith("data:image/jpeg"):
        try:
            locations = await asyncio.to_thread(
                VLAService.locate_objects_in_map, map_image, topology
            )
        except Exception as e:
            logger.warning(f"[Step 3/3] Fallback to parametric bounds: {e}")

    loc_by_id = {loc["object_id"]: loc for loc in locations if "object_id" in loc}
    for a in topology.get("static_anchors", []):
        aid = a.get("anchor_id")
        if aid in loc_by_id:
            l = loc_by_id[aid]
            a["bbox"] = [l["ymin"], l["xmin"], l["ymax"], l["xmax"]]
    for d in topology.get("dynamic_objects", []):
        oid = d.get("object_id")
        if oid in loc_by_id:
            l = loc_by_id[oid]
            d["bbox"] = [l["ymin"], l["xmin"], l["ymax"], l["xmax"]]

    parametric_svg = generate_parametric_svg_data_url(topology, locations)
    store.save_node(
        workspace_id=workspace_id,
        node_name=actual_name,
        topology=topology,
        locations=locations,
        map_image=map_image,
        parametric_svg=parametric_svg,
        images=gemini_images,
        increment_scan=True,
    )
    _sync_legacy_globals(workspace_id)

    yield {
        "step": 4,
        "status": "running",
        "label": "4. 3DGS, NeRF & 360° Spatial Twin Synthesis",
    }
    try:
        bundle = await asyncio.to_thread(
            build_spatial_reconstruction, topology, locations, gemini_images, map_image
        )
        rec_payload = pack_reconstruction_response(actual_name, workspace_id, bundle)
        store.save_reconstruction(
            workspace_id,
            actual_name,
            rec_payload,
            generate_splat_binary(bundle),
            generate_ply_point_cloud(bundle),
        )
        yield {
            "step": 4,
            "status": "done",
            "label": f"4. Spatial Twin Ready ({bundle.stats['point_count']:,} pts, {bundle.stats['splat_count']:,} 3DGS)",
        }
    except Exception as e:
        logger.warning(f"[Step 4/4] Spatial reconstruction skipped: {e}")

    final_resp = UploadNodeResponse(
        status="success",
        node_name=actual_name,
        topology=SpatialNode(**topology),
        map_image=map_image,
        parametric_svg=parametric_svg,
        locations=[ObjectLocation(**loc) for loc in locations],
        engine=effective_engine,
        message=f"Successfully synthesized '{actual_name}' from {len(gemini_images)} photos."
    )
    yield {"step": 4, "status": "complete", "result": final_resp}


@app.post("/api/upload-node", response_model=UploadNodeResponse, tags=["VLA Pipeline"])
async def upload_node(
    request: Request,
    node_name: str = Form(...),
    images: List[UploadFile] = File(...),
    engine: str = Form("gemini-pro"),
    workspace_id: str = Form("default"),
):
    _check_vla_rate_limit(request)
    gemini_images = await _read_uploaded_images(images, workspace_id)
    try:
        final_result = None
        async for evt in _run_vla_pipeline(gemini_images, node_name, engine, workspace_id):
            if evt.get("status") == "complete":
                final_result = evt["result"]
        return final_result
    except Exception as e:
        logger.error(f"VLA Pipeline execution failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"VLA processing error: {str(e)}"
        )


@app.post("/api/upload-node/stream", tags=["VLA Pipeline"])
async def upload_node_stream(
    request: Request,
    node_name: str = Form(...),
    images: List[UploadFile] = File(...),
    engine: str = Form("gemini-pro"),
    workspace_id: str = Form("default"),
):
    _check_vla_rate_limit(request)
    gemini_images = await _read_uploaded_images(images, workspace_id)

    async def event_generator():
        try:
            async for evt in _run_vla_pipeline(gemini_images, node_name, engine, workspace_id):
                if evt.get("status") == "complete":
                    payload = {
                        "step": evt.get("step", 4),
                        "status": "complete",
                        "result": evt["result"].model_dump(),
                    }
                    yield f"data: {json.dumps(payload)}\n\n"
                else:
                    yield f"data: {json.dumps(evt)}\n\n"
                    await asyncio.sleep(0.01)
        except Exception as e:
            logger.error(f"Streaming VLA error: {e}", exc_info=True)
            yield f"data: {json.dumps({'status': 'error', 'detail': str(e)})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/chat", response_model=ChatResponse, tags=["Spatial Reasoning"])
async def chat(payload: ChatPayload, request: Request):
    _check_vla_rate_limit(request)
    ws_id = payload.workspace_id or "default"
    _seed_default_sample_topology(ws_id)
    ws_nodes = store.node_data.get(ws_id, {})

    target_node = payload.node_name
    unquoted_name = urllib.parse.unquote(target_node) if target_node else ""
    topology = ws_nodes.get(target_node) or ws_nodes.get(unquoted_name)

    if not topology:
        if ws_nodes:
            target_node = list(ws_nodes.keys())[-1]
            topology = ws_nodes[target_node]
        else:
            return ChatResponse(
                response="No spatial environment data is currently loaded. Please upload 8 directional images on the left to initiate the VLA mapping pipeline!",
                node_name=target_node or "none",
                engine=payload.engine
            )

    try:
        ws_maps = store.node_map_images.get(ws_id, {})
        ws_imgs = store.node_images.get(ws_id, {})
        map_img = ws_maps.get(target_node) or ws_maps.get(unquoted_name)
        source_imgs = ws_imgs.get(target_node) or ws_imgs.get(unquoted_name)

        response_text = await asyncio.to_thread(
            VLAService.chat_with_environment,
            query=payload.query,
            topology=topology,
            history=payload.history,
            map_image_b64=map_img,
            source_images=source_imgs,
            engine=payload.engine,
        )
        return ChatResponse(response=response_text, node_name=target_node, engine=payload.engine)
    except Exception as e:
        anchors = [a.get("anchor_id") for a in topology.get("static_anchors", [])]
        objects = [d.get("object_id") for d in topology.get("dynamic_objects", [])]
        fallback_msg = (
            f"[{target_node} — Local SLAM Graph Summary] "
            f"Static anchors: {', '.join(anchors) or 'none'}. "
            f"Dynamic objects: {', '.join(objects) or 'none'}. "
            f"(Live Gemini API unavailable: {str(e)})"
        )
        return ChatResponse(
            response=fallback_msg,
            node_name=target_node,
            engine=payload.engine
        )


@app.post("/api/query-planner", response_model=QueryPlannerResponse, tags=["Navigation"])
async def query_planner(payload: QueryPayload, request: Request):
    _check_vla_rate_limit(request)
    ws_id = payload.workspace_id or "default"
    _seed_default_sample_topology(ws_id)
    g = store.graphs.get(ws_id, session_graph)
    ws_nodes = store.node_data.get(ws_id, node_data)
    ws_locs = store.node_locations.get(ws_id, {})

    current_node = payload.current_node
    nodes_list = list(g.nodes())
    edges_list = list(g.edges())

    if current_node not in nodes_list and nodes_list:
        current_node = nodes_list[0]

    context_data = {
        n: {
            "static_anchors": [a.get("anchor_id") for a in ws_nodes.get(n, {}).get("static_anchors", [])],
            "dynamic_objects": [d.get("object_id") for d in ws_nodes.get(n, {}).get("dynamic_objects", [])],
        }
        for n in nodes_list
    }

    try:
        result = await asyncio.to_thread(
            VLAService.plan_trajectory,
            nodes=nodes_list,
            edges=edges_list,
            context_data=context_data,
            current_node=current_node,
            user_query=payload.user_query,
            engine=payload.engine,
        )
        plan_nodes = result.get("plan") or ([current_node] if current_node else [])
        dest_node = plan_nodes[-1] if plan_nodes else current_node
        mission = generate_ros2_mission(
            dest_node,
            ws_nodes.get(dest_node, {}),
            ws_locs.get(dest_node)
        )
        return QueryPlannerResponse(
            status=result.get("status", "success"),
            plan=plan_nodes,
            message=result.get("message", "Route calculated."),
            waypoints=mission.get("waypoints", [])
        )
    except Exception:
        q_lower = payload.user_query.lower()
        matched_node = current_node
        matched_entity = None
        for n in nodes_list:
            topo = ws_nodes.get(n, {})
            for a in topo.get("static_anchors", []):
                aid = a.get("anchor_id", "")
                if aid and (aid.lower() in q_lower or aid.replace("_", " ").lower() in q_lower):
                    matched_node = n
                    matched_entity = aid
                    break
            for d in topo.get("dynamic_objects", []):
                oid = d.get("object_id", "")
                if oid and (oid.lower() in q_lower or oid.replace("_", " ").lower() in q_lower):
                    matched_node = n
                    matched_entity = oid
                    break

        try:
            plan_nodes = nx.shortest_path(g, current_node, matched_node) if current_node != matched_node else [current_node]
        except Exception:
            plan_nodes = [current_node, matched_node] if current_node != matched_node else [current_node]

        mission = generate_ros2_mission(
            matched_node,
            ws_nodes.get(matched_node, {}),
            ws_locs.get(matched_node)
        )
        all_wps = mission.get("waypoints", [])
        if matched_entity:
            filtered = [w for w in all_wps if w.get("object_id") == matched_entity]
            if filtered:
                all_wps = filtered

        return QueryPlannerResponse(
            status="success",
            plan=plan_nodes,
            message=f"Planned deterministic SLAM trajectory across {len(plan_nodes)} node(s) targeting '{matched_entity or matched_node}'.",
            waypoints=all_wps
        )


@app.get("/api/graph", response_model=GraphResponse, tags=["Topology"])
async def get_graph(workspace_id: str = Query("default")):
    _seed_default_sample_topology(workspace_id)
    g = store.graphs.get(workspace_id, session_graph)
    ws_nodes = store.node_data.get(workspace_id, node_data)
    ws_maps = store.node_map_images.get(workspace_id, node_map_images)
    ws_svgs = store.node_parametric_svgs.get(workspace_id, {})
    ws_locs = store.node_locations.get(workspace_id, {})

    nodes = [
        GraphNode(
            id=n,
            data={"label": n},
            vla=ws_nodes.get(n),
            map_image=ws_maps.get(n),
            parametric_svg=ws_svgs.get(n),
            locations=[ObjectLocation(**loc) for loc in ws_locs.get(n, [])]
        )
        for n in g.nodes()
    ]
    edges = [
        GraphEdge(id=f"e-{u}-{v}", source=u, target=v)
        for u, v in g.edges()
    ]
    return GraphResponse(nodes=nodes, edges=edges, workspace_id=workspace_id)


async def _get_or_build_reconstruction(workspace_id: str, node_id: str) -> Dict[str, Any]:
    _seed_default_sample_topology(workspace_id)
    unquoted_id = urllib.parse.unquote(node_id)
    ws_nodes = store.node_data.get(workspace_id, {})

    resolved_id: Optional[str] = None
    if unquoted_id in ws_nodes:
        resolved_id = unquoted_id
    elif node_id in ws_nodes:
        resolved_id = node_id

    if resolved_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Node '{unquoted_id}' not found",
        )

    cached = store.get_reconstruction(workspace_id, resolved_id)
    if cached is not None:
        return cached

    topo = ws_nodes[resolved_id]
    locs = store.node_locations.get(workspace_id, {}).get(resolved_id) or derive_default_locations(topo)
    imgs = store.node_images.get(workspace_id, {}).get(resolved_id) or []
    map_img = store.node_map_images.get(workspace_id, {}).get(resolved_id)

    bundle = await asyncio.to_thread(
        build_spatial_reconstruction, topo, locs, imgs, map_img
    )
    payload = pack_reconstruction_response(resolved_id, workspace_id, bundle)
    splat_bytes = generate_splat_binary(bundle)
    ply_bytes = generate_ply_point_cloud(bundle)
    store.save_reconstruction(workspace_id, resolved_id, payload, splat_bytes, ply_bytes)
    return {
        "payload": payload,
        "splat_blob": splat_bytes,
        "ply_blob": ply_bytes,
    }


@app.get("/api/node/{node_id:path}/images", response_model=NodeImagesResponse, tags=["Topology"])
async def get_node_images(node_id: str, workspace_id: str = Query("default")):
    _seed_default_sample_topology(workspace_id)
    unquoted_id = urllib.parse.unquote(node_id)
    ws_nodes = store.node_data.get(workspace_id, node_data)
    if unquoted_id not in ws_nodes and node_id not in ws_nodes:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Node '{unquoted_id}' not found.",
        )
    ws_imgs = store.node_images.get(workspace_id, node_images)
    images = ws_imgs.get(unquoted_id) or ws_imgs.get(node_id, [])

    result = [f"data:{img['mime_type']};base64,{img['data']}" for img in images]
    return NodeImagesResponse(node_id=unquoted_id, images=result, count=len(result))


@app.get(
    "/api/node/{node_id:path}/reconstruction",
    response_model=SpatialReconstructionResponse,
    tags=["3D Reconstruction"],
)
async def get_node_reconstruction(node_id: str, workspace_id: str = Query("default")):
    rec = await _get_or_build_reconstruction(workspace_id, node_id)
    return SpatialReconstructionResponse(**rec["payload"])


@app.get("/api/node/{node_id:path}/benchmark", tags=["Benchmarks"])
async def get_node_benchmark(
    node_id: str,
    workspace_id: str = Query("default"),
    robot_radius_m: float = Query(DEFAULT_ROBOT_RADIUS_M, ge=0.05, le=1.5),
    format: str = Query("json"),
):
    _seed_default_sample_topology(workspace_id)
    unquoted_id = urllib.parse.unquote(node_id)
    ws_nodes = store.node_data.get(workspace_id, node_data)
    ws_locs = store.node_locations.get(workspace_id, {})
    resolved_id = unquoted_id if unquoted_id in ws_nodes else (node_id if node_id in ws_nodes else None)
    if resolved_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Node '{unquoted_id}' not found in workspace '{workspace_id}'.",
        )
    topo = ws_nodes[resolved_id]
    locs = ws_locs.get(resolved_id) or derive_default_locations(topo)
    report = evaluate_spatial_benchmark(
        resolved_id,
        topo,
        locs,
        workspace_id=workspace_id,
        robot_radius_m=robot_radius_m,
    )
    fmt = format.strip().lower()
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", resolved_id).strip("_") or "spatial_node"
    if fmt == "csv":
        return Response(
            content=benchmark_report_to_csv(report),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_benchmark.csv"'},
        )
    return report


@app.post("/api/node/{node_id:path}/benchmark", tags=["Benchmarks"])
async def evaluate_node_benchmark(
    node_id: str,
    body: Dict[str, Any] = Body(default={}),
):
    workspace_id = str(body.get("workspace_id") or "default")
    robot_radius_m = float(body.get("robot_radius_m") or DEFAULT_ROBOT_RADIUS_M)
    fmt = str(body.get("format") or "json").strip().lower()
    gt_topo = body.get("ground_truth_topology")
    gt_locs = body.get("ground_truth_locations")

    _seed_default_sample_topology(workspace_id)
    unquoted_id = urllib.parse.unquote(node_id)
    ws_nodes = store.node_data.get(workspace_id, node_data)
    ws_locs = store.node_locations.get(workspace_id, {})
    resolved_id = unquoted_id if unquoted_id in ws_nodes else (node_id if node_id in ws_nodes else None)
    if resolved_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Node '{unquoted_id}' not found in workspace '{workspace_id}'.",
        )
    topo = ws_nodes[resolved_id]
    locs = ws_locs.get(resolved_id) or derive_default_locations(topo)
    report = evaluate_spatial_benchmark(
        resolved_id,
        topo,
        locs,
        workspace_id=workspace_id,
        robot_radius_m=robot_radius_m,
        ground_truth_topology=gt_topo if isinstance(gt_topo, dict) else None,
        ground_truth_locations=gt_locs if isinstance(gt_locs, list) else None,
    )
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", resolved_id).strip("_") or "spatial_node"
    if fmt == "csv":
        return Response(
            content=benchmark_report_to_csv(report),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_benchmark.csv"'},
        )
    return report


@app.get("/api/node/{node_id:path}/export", tags=["CAD & Robotics Export"])
async def export_node_artifact(
    node_id: str,
    format: str = Query("svg"),
    workspace_id: str = Query("default"),
):
    _seed_default_sample_topology(workspace_id)
    unquoted_id = urllib.parse.unquote(node_id)
    ws_nodes = store.node_data.get(workspace_id, node_data)
    ws_locs = store.node_locations.get(workspace_id, {})

    resolved_id = unquoted_id if unquoted_id in ws_nodes else (node_id if node_id in ws_nodes else None)
    if resolved_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Node '{unquoted_id}' not found in workspace '{workspace_id}'."
        )
    topo = ws_nodes[resolved_id]
    locs = ws_locs.get(resolved_id) or derive_default_locations(topo)
    fmt = format.strip().lower()
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", resolved_id).strip("_") or "spatial_node"

    if fmt == "svg":
        return Response(
            content=generate_parametric_svg(topo, locs),
            media_type="image/svg+xml",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_blueprint.svg"'}
        )
    if fmt == "dxf":
        return Response(
            content=generate_dxf_blueprint(topo, locs),
            media_type="application/dxf",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_cad.dxf"'}
        )
    if fmt == "ros2":
        return Response(
            content=json.dumps(generate_ros2_mission(resolved_id, topo, locs), indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_nav2_waypoints.json"'}
        )
    if fmt == "json":
        payload = {
            "node_name": resolved_id,
            "workspace_id": workspace_id,
            "topology": topo,
            "locations": locs,
        }
        return Response(
            content=json.dumps(payload, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_topology.json"'}
        )
    if fmt == "ply":
        rec = await _get_or_build_reconstruction(workspace_id, resolved_id)
        return Response(
            content=rec["ply_blob"],
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_pointcloud.ply"'}
        )
    if fmt == "splat":
        rec = await _get_or_build_reconstruction(workspace_id, resolved_id)
        return Response(
            content=rec["splat_blob"],
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_3dgs.splat"'}
        )
    if fmt == "nerf_grid":
        rec = await _get_or_build_reconstruction(workspace_id, resolved_id)
        rec_payload = rec["payload"]
        stats = rec_payload.get("stats") or {}
        aabb = rec_payload.get("nerf_aabb_m") or [[-5.0, 0.0, -3.75], [5.0, 2.8, 3.75]]
        nerf_pkg = {
            "node_name": rec_payload.get("node_name", resolved_id),
            "resolution": stats.get("nerf_grid_shape", [64, 32, 64]),
            "nerf_aabb_m": aabb,
            "aabb_min": aabb[0],
            "aabb_max": aabb[1],
            "encoding": "zlib_uint8_rgba_sigma",
            "data_b64": rec_payload["nerf_grid_b64"],
        }
        return Response(
            content=json.dumps(nerf_pkg, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_nerf_grid.json"'}
        )

    if fmt == "benchmark_json":
        report = evaluate_spatial_benchmark(resolved_id, topo, locs, workspace_id=workspace_id)
        return Response(
            content=json.dumps(report, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_benchmark.json"'},
        )
    if fmt == "benchmark_csv":
        report = evaluate_spatial_benchmark(resolved_id, topo, locs, workspace_id=workspace_id)
        return Response(
            content=benchmark_report_to_csv(report),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_benchmark.csv"'},
        )

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=(
            f"Unsupported export format '{fmt}'. Supported formats: "
            "svg, dxf, ros2, json, ply, splat, nerf_grid, benchmark_json, benchmark_csv."
        ),
    )


@app.get("/api/node/{node_id:path}", response_model=SpatialNode, tags=["Topology"])
async def get_node_detail(node_id: str, workspace_id: str = Query("default")):
    _seed_default_sample_topology(workspace_id)
    unquoted_id = urllib.parse.unquote(node_id)
    ws_nodes = store.node_data.get(workspace_id, node_data)
    data = ws_nodes.get(unquoted_id) or ws_nodes.get(node_id)
    if not data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Node '{unquoted_id}' not found in active session."
        )
    return SpatialNode(**data)


frontend_dist = os.path.join(os.path.dirname(__file__), "out")
if os.path.exists(os.path.join(frontend_dist, "_next")):
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="static")
else:
    @app.get("/", include_in_schema=False)
    def root_status():
        return read_root()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", os.environ.get("BACKEND_PORT", 8000)))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
