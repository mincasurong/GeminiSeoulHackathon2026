import os
from google.genai import types

# ─── Gemini Model Configuration (v4 Architecture) ─────────────────
# Supports dual-engine routing:
# - Gemini 4 Neon ("gemini-4-neon") for deep SLAM topology, reasoning & planning
# - Gemini 4 Helium ("gemini-4-helium") for low-latency drafting, blueprint synthesis & grounding

MODEL_PRO = os.getenv("GEMINI_PRO_MODEL", "gemini-4-neon")
MODEL_FLASH = os.getenv("GEMINI_FLASH_MODEL", "gemini-4-helium")

THINKING_LEVEL_HIGH = os.getenv("GEMINI_THINKING_LEVEL", "HIGH").upper()
THINKING_LEVEL_LOW = "LOW"
THINKING_LEVEL_MINIMAL = "MINIMAL"
VALID_THINKING_LEVELS = {"MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"}

# Step 1: Topology Extraction (360° SLAM keypoints & relational property graph)
MODEL_TOPOLOGY = MODEL_PRO

# Step 2a: Layout Description (Text-Bridge material, texture & geometric drafting)
MODEL_LAYOUT = MODEL_FLASH

# Step 2b: Bird's-Eye Map Generation (Photorealistic 2D orthographic floor plan synthesis)
MODEL_IMAGE = os.getenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image")

# Step 3: Object Localization (bounding box coordinate detection)
MODEL_LOCALIZATION = MODEL_FLASH

# Spatial Chat / Multimodal Environmental Q&A
MODEL_CHAT = MODEL_PRO

# Trajectory Planner (goal-driven graph traversal & navigation)
MODEL_PLANNER = MODEL_PRO


def build_thinking_config(level: str = THINKING_LEVEL_HIGH) -> types.ThinkingConfig:
    """Build ThinkingConfig using thinking_level (never thinking_budget) for Gemini 4."""
    normalized = (level or THINKING_LEVEL_HIGH).strip().upper()
    if normalized not in VALID_THINKING_LEVELS:
        normalized = "HIGH"
    return types.ThinkingConfig(thinking_level=types.ThinkingLevel(normalized))


def resolve_engine_model(engine: str | None, default_model: str) -> str:
    """Resolve runtime engine selection ('gemini-4-neon', 'gemini-4-helium', or default 'gemini')."""
    if not engine or engine == "gemini":
        return default_model
    normalized = engine.strip().lower()
    if normalized in ("gemini-4-neon", "neon", "pro", "gemini-4-argon", "argon"):
        return MODEL_PRO
    if normalized in (
        "gemini-4-helium",
        "helium",
        "gemini-4-hydrogen",
        "hydrogen",
        "flash",
        "gemini-3.8-flash",
        "gemini-3.7-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "3.8-flash",
        "3.7-flash",
    ):
        return MODEL_FLASH
    return default_model
