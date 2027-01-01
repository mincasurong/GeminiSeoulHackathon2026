const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api";
const STORAGE_SESSION_TOKEN_KEY = "spatial_os_session_token";
const STORAGE_PROFILE_KEY = "spatial_os_user_profile";

export function getSessionToken(): string | null {
    if (typeof window === "undefined") return null;
    try {
        const direct = localStorage.getItem(STORAGE_SESSION_TOKEN_KEY);
        if (direct) return direct;
        const rawProfile = localStorage.getItem(STORAGE_PROFILE_KEY);
        if (rawProfile) {
            const parsed = JSON.parse(rawProfile);
            if (parsed?.session_token) return parsed.session_token;
        }
    } catch {
        // ignore storage access errors
    }
    return null;
}

export function setSessionToken(token: string | null): void {
    if (typeof window === "undefined") return;
    try {
        if (token) {
            localStorage.setItem(STORAGE_SESSION_TOKEN_KEY, token);
        } else {
            localStorage.removeItem(STORAGE_SESSION_TOKEN_KEY);
        }
    } catch {
        // ignore storage access errors
    }
}

function buildHeaders(extra: Record<string, string> = {}): Record<string, string> {
    const headers: Record<string, string> = { ...extra };
    const token = getSessionToken();
    if (token) {
        headers["Authorization"] = `Bearer ${token}`;
    }
    return headers;
}

export type EngineType = "gemini-pro" | "gemini-flash" | "gemini";
export type SubscriptionTier = "free" | "pro" | "enterprise";
export type ExportFormat =
    | "svg"
    | "dxf"
    | "ros2"
    | "json"
    | "ply"
    | "splat"
    | "nerf_grid"
    | "benchmark_json"
    | "benchmark_csv";

export interface BenchmarkWallOrthogonality {
    vertex_count: number;
    mean_angle_error_deg: number;
    max_angle_error_deg: number;
    orthogonal_edge_ratio: number;
    manhattan_edge_ratio: number;
    orthogonality_score: number;
    polygon_area_m2: number;
    perimeter_m: number;
    isoperimetric_quotient: number;
    loop_closure_verified: boolean;
}

export interface BenchmarkSceneGraphF1 {
    evaluation_mode: "structural_consistency" | "external_ground_truth";
    entity_count: number;
    grounded_count: number;
    relation_count: number;
    anchor_grounding_precision: number;
    anchor_grounding_recall: number;
    anchor_grounding_f1: number;
    relation_integrity_f1: number;
    seam_closure_f1: number;
    mean_bbox_iou: number | null;
    bbox_f1_at_50: number | null;
    composite_graph_f1: number;
}

export interface BenchmarkNav2Waypoint {
    object_id: string;
    x_m: number;
    y_m: number;
    obstacle_clearance_m: number;
    wall_clearance_m: number;
    effective_clearance_m: number;
    nearest_obstacle: string;
    status: "SAFE" | "TIGHT" | "COLLISION";
}

export interface BenchmarkNav2Clearance {
    robot_radius_m: number;
    total_waypoint_count: number;
    safe_waypoint_count: number;
    collision_free_ratio: number;
    min_obstacle_clearance_m: number;
    mean_obstacle_clearance_m: number;
    min_wall_clearance_m: number;
    path_length_m: number;
    direct_ratio: number;
    waypoints: BenchmarkNav2Waypoint[];
}

export interface BenchmarkPipelineRow {
    label: string;
    orthogonality_score: number;
    mean_angle_error_deg: number;
    manhattan_edge_ratio: number;
    composite_graph_f1: number;
    anchor_grounding_f1: number;
    relation_integrity_f1: number;
    seam_closure_f1: number;
    min_obstacle_clearance_m: number;
    min_wall_clearance_m: number;
    collision_free_ratio: number;
}

export interface BenchmarkReport {
    schema_version: string;
    node_name: string;
    workspace_id: string;
    generated_at: string;
    metric_room_envelope_m: {
        width_m: number;
        depth_m: number;
        ceiling_height_m: number;
    };
    evaluation_mode: "structural_consistency" | "external_ground_truth";
    robot_radius_m: number;
    active_pipeline: string;
    wall_orthogonality: BenchmarkWallOrthogonality;
    scene_graph_f1: BenchmarkSceneGraphF1;
    nav2_clearance: BenchmarkNav2Clearance;
    pipelines: Record<string, BenchmarkPipelineRow>;
    deltas: {
        orthogonality_score_delta: number;
        mean_angle_error_deg_delta: number;
        composite_graph_f1_delta: number;
        min_wall_clearance_m_delta: number;
        collision_free_ratio_delta: number;
    };
}
export type GeometryPrimitive = "box" | "cylinder" | "plane" | "recess";

export interface MaterialPBR {
    roughness: number;
    metallic: number;
    opacity: number;
    emissive: number;
    base_color_hex?: string | null;
}

export interface SeamKeypoint {
    keypoint_id: string;
    adjacent_pair: number[];
    bearing_degrees: number;
    visual_feature: string;
    estimated_distance_m?: number;
}

export interface LoopClosure {
    pair: number[];
    shared_landmarks: string[];
    closure_verified: boolean;
    notes?: string;
}

export interface SpatialRelation {
    source: string;
    relation: string;
    target: string;
    cardinal_direction?: string;
    distance_estimate?: string;
}

export interface RoomGeometry {
    shape?: string;
    approx_dimensions?: string;
    flooring_material?: string;
    wall_finish?: string;
    center_description?: string;
    perimeter_keypoints_order?: string[];
    polygon_points?: number[][];
    ceiling_height_m?: number;
    camera_height_m?: number;
    room_width_m?: number | null;
    room_depth_m?: number | null;
}

export interface StaticAnchor {
    anchor_id: string;
    type: string;
    cardinal_direction?: string;
    description: string;
    image_indices: number[];
    associated_keypoints?: string[];
    bbox?: number[];
    height_m?: number;
    elevation_m?: number;
    depth_m?: number | null;
    geometry_primitive?: GeometryPrimitive | string;
    material_pbr?: MaterialPBR;
}

export interface DynamicObject {
    object_id: string;
    type: string;
    cardinal_direction?: string;
    description: string;
    image_indices: number[];
    relative_to_keypoint?: string;
    bbox?: number[];
    height_m?: number;
    elevation_m?: number;
    depth_m?: number | null;
    geometry_primitive?: GeometryPrimitive | string;
    material_pbr?: MaterialPBR;
}

export interface NavigableEdge {
    edge_id: string;
    cardinal_direction?: string;
    description: string;
    visual_cue: string;
    keypoint_anchor?: string;
}

export interface SpatialNode {
    node_name: string;
    room_geometry?: RoomGeometry;
    seam_keypoints?: SeamKeypoint[];
    loop_closure?: LoopClosure;
    static_anchors: StaticAnchor[];
    dynamic_objects: DynamicObject[];
    spatial_relations?: SpatialRelation[];
    navigable_edges: NavigableEdge[];
}

export interface CameraPose {
    sector_index: number;
    label: string;
    nominal_yaw_deg: number;
    adjusted_yaw_deg: number;
    fov_h_deg: number;
    fov_v_deg: number;
    position_m: number[];
    seam_ncc_confidence: number;
    gain_rgb: number[];
}

export interface ReconstructionStats {
    point_count: number;
    splat_count: number;
    nerf_grid_shape: number[];
    panorama_size: number[];
    room_dimensions_m: number[];
    loop_closure_residual_deg: number;
    synthesis_ms: number;
}

export interface SpatialReconstructionResponse {
    node_name: string;
    workspace_id: string;
    stats: ReconstructionStats;
    camera_poses: CameraPose[];
    panorama_equirect_b64: string;
    point_cloud_b64: string;
    splat_binary_b64: string;
    nerf_grid_b64: string;
    nerf_aabb_m: number[][];
}

export interface GraphNodeSummary {
    id: string;
    data?: Record<string, unknown>;
    vla?: SpatialNode;
    map_image?: string;
    parametric_svg?: string;
    locations?: ObjectLocation[];
}

export interface GraphEdgeRecord {
    id: string;
    source: string;
    target: string;
}

export interface SampleSceneSummary {
    id: string;
    name: string;
    category: string;
    dimensions: string;
    description: string;
    highlights: string[];
    anchors_count: number;
    objects_count: number;
    keypoints_count: number;
}

export interface SampleSceneLoadResponse {
    status: string;
    scene_id: string;
    node_name: string;
    workspace_id: string;
    topology: SpatialNode;
    locations: ObjectLocation[];
    map_image: string;
    parametric_svg: string;
}

export interface GraphResponse {
    nodes: GraphNodeSummary[];
    edges: GraphEdgeRecord[];
    workspace_id?: string;
}

export interface ObjectLocation {
    object_id: string;
    ymin: number;
    xmin: number;
    ymax: number;
    xmax: number;
}

export interface EngineInfo {
    id: EngineType;
    name: string;
    available: boolean;
    tier?: SubscriptionTier;
    badge?: string;
}

export interface WorkspaceInfo {
    workspace_id: string;
    tier: SubscriptionTier;
    plan_name: string;
    scans_used: number;
    scans_limit: number;
    allowed_engines: string[];
    features: string[];
    nodes_count: number;
    subscription_status?: string;
    billing_cycle?: string;
    last_order_id?: string | null;
}

export interface EmailDeliveryStatus {
    sent: boolean;
    provider: string;
    to: string;
    requiresActivation?: boolean;
    centralRelaySent?: boolean;
    mailtoUrl: string;
    detail?: string | null;
}

export interface PaymentReceipt {
    order_id: string;
    workspace_id: string;
    user_email: string;
    tier: SubscriptionTier;
    plan_name: string;
    billing_cycle: "monthly" | "annual";
    payment_method: "card" | "kakaopay" | "stripe";
    amount_krw: number;
    amount_usd: number;
    amount_label: string;
    status: string;
    paid_at: string;
}

export interface StreamProgressEvent {
    step?: number;
    status: string;
    label?: string;
    node_name?: string;
    parametric_svg?: string;
    result?: {
        status: string;
        node_name: string;
        topology: SpatialNode;
        map_image: string;
        parametric_svg?: string;
        locations: ObjectLocation[];
        engine: string;
        message: string;
    };
    detail?: string;
}

export const api = {
    uploadNode: async (formData: FormData) => {
        const res = await fetch(`${API_BASE_URL}/upload-node`, {
            method: "POST",
            headers: buildHeaders(),
            credentials: "include",
            body: formData,
            signal: AbortSignal.timeout(600_000),
        });
        return res.json();
    },

    uploadNodeStream: async (
        formData: FormData,
        onEvent: (evt: StreamProgressEvent) => void
    ) => {
        const res = await fetch(`${API_BASE_URL}/upload-node/stream`, {
            method: "POST",
            headers: buildHeaders(),
            credentials: "include",
            body: formData,
            signal: AbortSignal.timeout(600_000),
        });
        if (!res.ok || !res.body) {
            const errJson = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
            throw new Error(errJson.detail || "Upload stream failed");
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let finalResult: StreamProgressEvent["result"] | null = null;

        while (true) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const chunks = buffer.split("\n\n");
            buffer = chunks.pop() || "";

            for (const chunk of chunks) {
                const line = chunk.trim();
                if (!line.startsWith("data:")) continue;
                const jsonStr = line.slice(5).trim();
                if (!jsonStr) continue;
                const parsed: StreamProgressEvent = JSON.parse(jsonStr);
                onEvent(parsed);
                if (parsed.status === "error") {
                    throw new Error(parsed.detail || "VLA pipeline error");
                }
                if (parsed.status === "complete" && parsed.result) {
                    finalResult = parsed.result;
                }
            }
        }
        return finalResult;
    },

    queryPlanner: async (
        userQuery: string,
        currentNode: string,
        engine: EngineType = "gemini-pro",
        workspaceId: string = "default"
    ) => {
        const res = await fetch(`${API_BASE_URL}/query-planner`, {
            method: "POST",
            headers: buildHeaders({ "Content-Type": "application/json" }),
            credentials: "include",
            body: JSON.stringify({
                user_query: userQuery,
                current_node: currentNode,
                engine,
                workspace_id: workspaceId,
            }),
            signal: AbortSignal.timeout(300_000),
        });
        return res.json();
    },

    getGraph: async (workspaceId: string = "default"): Promise<GraphResponse> => {
        const res = await fetch(
            `${API_BASE_URL}/graph?workspace_id=${encodeURIComponent(workspaceId)}`,
            {
                headers: buildHeaders(),
                credentials: "include",
            }
        );
        return res.json();
    },

    chat: async (
        query: string,
        nodeName: string,
        history: { role: string; text: string }[],
        engine: EngineType = "gemini-pro",
        workspaceId: string = "default"
    ) => {
        const res = await fetch(`${API_BASE_URL}/chat`, {
            method: "POST",
            headers: buildHeaders({ "Content-Type": "application/json" }),
            credentials: "include",
            body: JSON.stringify({
                query,
                node_name: nodeName,
                history,
                engine,
                workspace_id: workspaceId,
            }),
            signal: AbortSignal.timeout(300_000),
        });
        return res.json();
    },

    getNodeImages: async (nodeName: string, workspaceId: string = "default") => {
        const res = await fetch(
            `${API_BASE_URL}/node/${encodeURIComponent(nodeName)}/images?workspace_id=${encodeURIComponent(workspaceId)}`,
            {
                headers: buildHeaders(),
                credentials: "include",
            }
        );
        return res.json();
    },

    getSampleScenes: async (): Promise<{ scenes: SampleSceneSummary[] }> => {
        const res = await fetch(`${API_BASE_URL}/sample-scenes`, {
            headers: buildHeaders(),
            credentials: "include",
        });
        if (!res.ok) {
            throw new Error(`HTTP ${res.status}`);
        }
        return res.json();
    },

    loadSampleScene: async (
        sceneId: string,
        workspaceId: string = "default"
    ): Promise<SampleSceneLoadResponse> => {
        const res = await fetch(
            `${API_BASE_URL}/sample-scenes/${encodeURIComponent(sceneId)}/load?workspace_id=${encodeURIComponent(workspaceId)}`,
            {
                method: "POST",
                headers: buildHeaders(),
                credentials: "include",
            }
        );
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || `HTTP ${res.status}`);
        }
        return data as SampleSceneLoadResponse;
    },

    getEngines: async (): Promise<{ engines: EngineInfo[] }> => {
        const res = await fetch(`${API_BASE_URL}/engines`, {
            headers: buildHeaders(),
            credentials: "include",
        });
        return res.json();
    },

    getWorkspace: async (workspaceId: string = "default"): Promise<WorkspaceInfo> => {
        const res = await fetch(
            `${API_BASE_URL}/workspace?workspace_id=${encodeURIComponent(workspaceId)}`,
            {
                headers: buildHeaders(),
                credentials: "include",
            }
        );
        return res.json();
    },

    setWorkspaceTier: async (
        tier: SubscriptionTier,
        workspaceId: string = "default",
        userEmail?: string
    ): Promise<WorkspaceInfo> => {
        const res = await fetch(`${API_BASE_URL}/workspace/tier`, {
            method: "POST",
            headers: buildHeaders({ "Content-Type": "application/json" }),
            credentials: "include",
            body: JSON.stringify({
                workspace_id: workspaceId,
                tier,
                user_email: userEmail,
            }),
        });
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || `HTTP ${res.status}`);
        }
        return data;
    },

    createBillingOrder: async (payload: {
        workspace_id: string;
        user_email: string;
        user_name?: string;
        tier: SubscriptionTier;
        billing_cycle: "monthly" | "annual";
        payment_method: "card" | "kakaopay" | "stripe";
        organization_name?: string;
    }): Promise<{
        status: string;
        receipt: PaymentReceipt;
        workspace: WorkspaceInfo;
        emailDelivery: EmailDeliveryStatus;
        message: string;
    }> => {
        const res = await fetch(`${API_BASE_URL}/billing/create-order`, {
            method: "POST",
            headers: buildHeaders({ "Content-Type": "application/json" }),
            credentials: "include",
            body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || `HTTP ${res.status}`);
        }
        return data;
    },

    createBillingCheckout: async (payload: {
        workspace_id: string;
        user_email: string;
        user_name?: string;
        tier: SubscriptionTier;
        billing_cycle: "monthly" | "annual";
        payment_method: "card" | "kakaopay" | "stripe";
        card_last4?: string;
        organization_name?: string;
    }): Promise<{
        status: string;
        receipt: PaymentReceipt;
        workspace: WorkspaceInfo;
        emailDelivery?: EmailDeliveryStatus | null;
        message: string;
    }> => {
        const res = await fetch(`${API_BASE_URL}/billing/checkout`, {
            method: "POST",
            headers: buildHeaders({ "Content-Type": "application/json" }),
            credentials: "include",
            body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || `HTTP ${res.status}`);
        }
        return data;
    },

    submitB2bInquiry: async (payload: {
        name: string;
        email: string;
        organization: string;
        team_size?: string;
        use_case?: string;
        message: string;
        workspace_id?: string;
    }): Promise<{
        status: string;
        inquiry_id: string;
        emailDelivery: EmailDeliveryStatus;
        message: string;
    }> => {
        const res = await fetch(`${API_BASE_URL}/b2b/inquiry`, {
            method: "POST",
            headers: buildHeaders({ "Content-Type": "application/json" }),
            credentials: "include",
            body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || `HTTP ${res.status}`);
        }
        return data;
    },

    getBillingHistory: async (
        workspaceId: string = "default"
    ): Promise<{ workspace_id: string; payments: PaymentReceipt[]; count: number }> => {
        const res = await fetch(
            `${API_BASE_URL}/billing/history?workspace_id=${encodeURIComponent(workspaceId)}`,
            {
                headers: buildHeaders(),
                credentials: "include",
            }
        );
        return res.json();
    },

    cancelSubscription: async (payload: {
        workspace_id: string;
        user_email: string;
        order_id?: string;
    }): Promise<{
        status: string;
        canceled_order_id?: string;
        workspace: WorkspaceInfo;
        firestore_synced: boolean;
        message: string;
    }> => {
        const res = await fetch(`${API_BASE_URL}/billing/cancel`, {
            method: "POST",
            headers: buildHeaders({ "Content-Type": "application/json" }),
            credentials: "include",
            body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || `HTTP ${res.status}`);
        }
        return data;
    },

    getNodeReconstruction: async (
        nodeId: string,
        workspaceId: string = "default"
    ): Promise<SpatialReconstructionResponse> => {
        const res = await fetch(
            `${API_BASE_URL}/node/${encodeURIComponent(nodeId)}/reconstruction?workspace_id=${encodeURIComponent(workspaceId)}`,
            {
                headers: buildHeaders(),
                credentials: "include",
                signal: AbortSignal.timeout(300_000),
            }
        );
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || `HTTP ${res.status}`);
        }
        return data as SpatialReconstructionResponse;
    },

    getNodeBenchmark: async (
        nodeId: string,
        workspaceId: string = "default",
        robotRadiusM: number = 0.22
    ): Promise<BenchmarkReport> => {
        const res = await fetch(
            `${API_BASE_URL}/node/${encodeURIComponent(nodeId)}/benchmark?workspace_id=${encodeURIComponent(workspaceId)}&robot_radius_m=${encodeURIComponent(String(robotRadiusM))}&format=json`,
            {
                headers: buildHeaders(),
                credentials: "include",
            }
        );
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || `HTTP ${res.status}`);
        }
        return data as BenchmarkReport;
    },

    evaluateNodeBenchmark: async (
        nodeId: string,
        payload: {
            workspace_id?: string;
            robot_radius_m?: number;
            ground_truth_topology?: SpatialNode;
            ground_truth_locations?: ObjectLocation[];
        }
    ): Promise<BenchmarkReport> => {
        const res = await fetch(
            `${API_BASE_URL}/node/${encodeURIComponent(nodeId)}/benchmark`,
            {
                method: "POST",
                headers: buildHeaders({ "Content-Type": "application/json" }),
                credentials: "include",
                body: JSON.stringify(payload),
            }
        );
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || `HTTP ${res.status}`);
        }
        return data as BenchmarkReport;
    },

    getBenchmarkDownloadUrl: (
        nodeId: string,
        format: "json" | "csv",
        workspaceId: string = "default",
        robotRadiusM: number = 0.22
    ): string => {
        return `${API_BASE_URL}/node/${encodeURIComponent(nodeId)}/benchmark?workspace_id=${encodeURIComponent(workspaceId)}&robot_radius_m=${encodeURIComponent(String(robotRadiusM))}&format=${format}`;
    },

    getExportUrl: (
        nodeId: string,
        format: ExportFormat = "svg",
        workspaceId: string = "default"
    ): string => {
        return `${API_BASE_URL}/node/${encodeURIComponent(nodeId)}/export?format=${format}&workspace_id=${encodeURIComponent(workspaceId)}`;
    },

    getAdminOverview: async (adminEmail: string) => {
        const res = await fetch(
            `${API_BASE_URL}/admin/overview?admin_email=${encodeURIComponent(adminEmail)}`,
            {
                headers: buildHeaders(),
                credentials: "include",
            }
        );
        if (!res.ok) {
            throw new Error(`HTTP ${res.status}`);
        }
        return res.json();
    },

    adminUpdateUserTier: async (
        adminEmail: string,
        targetEmail: string,
        workspaceId: string,
        tier: SubscriptionTier
    ) => {
        const res = await fetch(`${API_BASE_URL}/admin/user-tier`, {
            method: "POST",
            headers: buildHeaders({ "Content-Type": "application/json" }),
            credentials: "include",
            body: JSON.stringify({
                admin_email: adminEmail,
                target_email: targetEmail,
                workspace_id: workspaceId,
                tier,
            }),
        });
        if (!res.ok) {
            throw new Error(`HTTP ${res.status}`);
        }
        return res.json();
    },
};
