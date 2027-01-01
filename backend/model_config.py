import os
from dotenv import load_dotenv
from google.genai import types

load_dotenv()

# ─── Gemini Model Configuration ──────────────────────────────────
# Configure via environment variables (see backend/.env.example):
# - Standard API key mode (default): set GOOGLE_API_KEY or GEMINI_API_KEY
# - Optional Vertex AI ADC mode: configure GOOGLE_GENAI_USE_VERTEXAI,
#   GOOGLE_CLOUD_PROJECT, and GOOGLE_CLOUD_LOCATION at runtime.
#
# Dual-engine routing defaults to publicly available GA Gemini models and can
# be overridden at runtime via GEMINI_PRO_MODEL, GEMINI_FLASH_MODEL, and
# GEMINI_IMAGE_MODEL environment variables.

USE_VERTEX_AI = os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "false").strip().lower() in (
    "1",
    "true",
    "yes",
)
VERTEX_PROJECT = (
    os.getenv("GOOGLE_CLOUD_PROJECT")
    or os.getenv("GCP_PROJECT")
    or ""
)
VERTEX_LOCATION = os.getenv("GOOGLE_CLOUD_LOCATION", "global")

MODEL_PRO = os.getenv("GEMINI_PRO_MODEL", "gemini-2.5-pro")
MODEL_FLASH = os.getenv("GEMINI_FLASH_MODEL", "gemini-2.5-flash")

THINKING_LEVEL_HIGH = os.getenv("GEMINI_THINKING_LEVEL", "HIGH").upper()
THINKING_LEVEL_LOW = "LOW"
THINKING_LEVEL_MINIMAL = "MINIMAL"
VALID_THINKING_LEVELS = {"MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"}

# Step 1: Topology Extraction (360° SLAM keypoints & relational property graph)
MODEL_TOPOLOGY = MODEL_PRO

# Step 2a: Layout Description (Text-Bridge material, texture & geometric drafting)
MODEL_LAYOUT = MODEL_FLASH

# Step 2b: Bird's-Eye Map Generation (Photorealistic 2D orthographic floor plan synthesis)
MODEL_IMAGE = os.getenv("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
MODEL_IMAGE_FALLBACK = os.getenv("GEMINI_IMAGE_FALLBACK_MODEL", "gemini-2.5-flash-image")

# Lightweight classification / routing model
MODEL_DECISION = os.getenv("GEMINI_DECISION_MODEL", "gemini-2.5-flash-lite")

# Step 3: Object Localization (bounding box coordinate detection)
MODEL_LOCALIZATION = MODEL_FLASH

# Spatial Chat / Multimodal Environmental Q&A
MODEL_CHAT = MODEL_PRO

# Trajectory Planner (goal-driven graph traversal & navigation)
MODEL_PLANNER = MODEL_PRO


def build_thinking_config(level: str = THINKING_LEVEL_HIGH) -> types.ThinkingConfig:
    """Build ThinkingConfig using thinking_level."""
    normalized = (level or THINKING_LEVEL_HIGH).strip().upper()
    if normalized not in VALID_THINKING_LEVELS:
        normalized = "HIGH"
    return types.ThinkingConfig(thinking_level=types.ThinkingLevel(normalized))


def resolve_engine_model(engine: str | None, default_model: str) -> str:
    """Resolve runtime engine selection ('gemini-pro', 'gemini-flash', or default 'gemini')."""
    if not engine or engine == "gemini":
        return default_model
    normalized = engine.strip().lower()
    if normalized in ("gemini-pro", "gemini-2.5-pro", "pro"):
        return MODEL_PRO
    if normalized in (
        "gemini-flash",
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash",
        "flash",
    ):
        return MODEL_FLASH
    return default_model
