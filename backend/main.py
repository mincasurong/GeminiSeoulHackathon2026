import os
import sys
import re
import time
import asyncio
import logging
import base64
import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from typing import List, Dict, Any, Optional

import networkx as nx
import uvicorn
from fastapi import FastAPI, Request, UploadFile, File, Form, HTTPException, Query, Response, status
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
    BillingCheckoutPayload, BillingCheckoutResponse, PaymentReceipt,
    BillingCancelPayload, BillingCancelResponse,
    SpatialReconstructionResponse,
)
from model_config import MODEL_FLASH, THINKING_LEVEL_HIGH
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
from storage import (
    WorkspaceStore,
    DEFAULT_GOOGLE_CLIENT_ID,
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
    "https://geminispace-mincasurong.cloud.run",
    "https://geminispace.mincasurong.com",
    "https://geminispace-app-551236665243.asia-northeast1.run.app",
    "https://geminispace-app-y74wbjgg5a-an.a.run.app",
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


@app.get("/api/info", tags=["System"])
def read_root():
    return {
        "status": "ok",
        "service": "SPATIAL_OS Cloud Backend",
        "version": "4.0.0",
        "active_nodes": len(session_graph.nodes())
    }


@app.get("/api/config", tags=["System"])
def get_runtime_config():
    return {
        "version": "4.0.0",
        "service": "SPATIAL_OS Cloud",
        "gcpProjectId": GCP_PROJECT_ID,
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


@app.post("/api/auth/google/verify", tags=["Authentication"])
async def verify_google_auth(payload: GoogleAuthVerifyPayload, response: Response):
    verified_email = (payload.email or "").strip()
    verified_name = (payload.name or "").strip()
    verified_picture = payload.avatarUrl

    if payload.idToken:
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
            if token_aud not in {DEFAULT_GOOGLE_CLIENT_ID, expected_client_id}:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Google id_token audience (aud) does not match DEFAULT_GOOGLE_CLIENT_ID.",
                )
            verified_email = token_info.get("email") or verified_email
            verified_name = token_info.get("name") or token_info.get("given_name") or verified_name
            verified_picture = token_info.get("picture") or verified_picture
        elif not payload.accessToken:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Google id_token.",
            )

    if payload.accessToken and not verified_email:
        try:
            req = urllib.request.Request(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {payload.accessToken}"},
            )
            user_info = await asyncio.to_thread(_fetch_json_url, req, 5.0)
            if user_info:
                verified_email = user_info.get("email") or verified_email
                verified_name = user_info.get("name") or user_info.get("given_name") or verified_name
                verified_picture = user_info.get("picture") or verified_picture
        except Exception as e:
            logger.warning(f"Google access_token userinfo fallback: {e}")

    if not verified_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email is required for Google authentication."
        )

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
            "region": "asia-northeast3",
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
def health_check():
    return {"status": "healthy", "nodes_count": len(session_graph.nodes())}


@app.get("/api/engines", response_model=EnginesResponse, tags=["Engines"])
async def get_engines():
    return EnginesResponse(
        engines=[
            EngineInfo(
                id="gemini-4-neon",
                name="Gemini 4 Neon (Deep SLAM & Reasoning)",
                available=True,
                tier="pro",
                badge="NEON PRO"
            ),
            EngineInfo(
                id="gemini-4-helium",
                name="Gemini 4 Helium (Ultra-Low Latency VLA · High Thinking)",
                available=True,
                tier="free",
                badge="HELIUM"
            ),
            EngineInfo(
                id="gemini",
                name="Gemini 4 Neon + Helium Hybrid",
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


@app.post("/api/billing/checkout", response_model=BillingCheckoutResponse, tags=["SaaS Billing & Checkout"])
async def create_billing_checkout(payload: BillingCheckoutPayload):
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
        return BillingCheckoutResponse(
            status="paid",
            receipt=PaymentReceipt(**receipt_dict),
            workspace=WorkspaceInfo(**ws_info),
            message=f"Subscription payment confirmed ({receipt_dict['amount_label']}). Upgraded to {ws_info['plan_name']}.",
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))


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
    effective_engine = engine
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
    engine: str = Form("gemini-4-neon"),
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
    engine: str = Form("gemini-4-neon"),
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

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Unsupported export format '{fmt}'. Supported formats: svg, dxf, ros2, json, ply, splat, nerf_grid."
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
