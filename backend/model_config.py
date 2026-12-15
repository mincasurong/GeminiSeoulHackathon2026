# ─── Gemini Model Configuration (v4 Architecture) ─────────────────
# Supports dual-engine routing:
# - Gemini 4 Neon ("gemini-4-neon") for deep SLAM topology, reasoning & planning
# - Gemini 4 Hydrogen ("gemini-4-hydrogen") for low-latency drafting, blueprint synthesis & grounding

MODEL_PRO = "gemini-4-neon"
MODEL_FLASH = "gemini-4-hydrogen"

# Step 1: Topology Extraction (360° SLAM keypoints & relational property graph)
MODEL_TOPOLOGY = MODEL_PRO

# Step 2a: Layout Description (Text-Bridge material, texture & geometric drafting)
MODEL_LAYOUT = MODEL_FLASH

# Step 2b: Bird's-Eye Map Generation (Photorealistic 2D orthographic floor plan synthesis)
MODEL_IMAGE = "gemini-3.1-flash-image"

# Step 3: Object Localization (bounding box coordinate detection)
MODEL_LOCALIZATION = MODEL_FLASH

# Spatial Chat / Multimodal Environmental Q&A
MODEL_CHAT = MODEL_PRO

# Trajectory Planner (goal-driven graph traversal & navigation)
MODEL_PLANNER = MODEL_PRO


def resolve_engine_model(engine: str | None, default_model: str) -> str:
    """Resolve runtime engine selection ('gemini-4-neon', 'gemini-4-hydrogen', or default 'gemini')."""
    if not engine or engine == "gemini":
        return default_model
    normalized = engine.strip().lower()
    if normalized in ("gemini-4-neon", "neon", "pro", "gemini-4-argon", "argon"):
        return MODEL_PRO
    if normalized in (
        "gemini-4-hydrogen",
        "hydrogen",
        "flash",
        "gemini-3.7-flash",
        "gemini-3.8-flash",
        "3.7-flash",
        "3.8-flash",
    ):
        return MODEL_FLASH
    return default_model
