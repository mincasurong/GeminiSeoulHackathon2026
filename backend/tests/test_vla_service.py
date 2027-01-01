import os
import pytest
import vla_service
from model_config import (
    USE_VERTEX_AI,
    VERTEX_PROJECT,
    VERTEX_LOCATION,
    MODEL_PRO,
    MODEL_FLASH,
    MODEL_IMAGE,
    MODEL_IMAGE_FALLBACK,
    MODEL_DECISION,
    THINKING_LEVEL_HIGH,
    THINKING_LEVEL_LOW,
    THINKING_LEVEL_MINIMAL,
    build_thinking_config,
    resolve_engine_model,
)
from vla_service import _clean_and_parse_json, DIRECTION_PRESETS, VLAService


def test_clean_and_parse_json_with_codeblock():
    raw_markdown = """```json
{
  "node_name": "conference_room",
  "static_anchors": [],
  "dynamic_objects": [],
  "navigable_edges": []
}
```"""
    result = _clean_and_parse_json(raw_markdown)
    assert isinstance(result, dict)
    assert result.get("node_name") == "conference_room"


def test_clean_and_parse_json_with_preamble():
    raw_text = """Here is the structured spatial topology:
{
  "node_name": "laboratory",
  "static_anchors": [],
  "dynamic_objects": [],
  "navigable_edges": []
}
Hope this helps!"""
    result = _clean_and_parse_json(raw_text)
    assert isinstance(result, dict)
    assert result.get("node_name") == "laboratory"


def test_clean_and_parse_json_empty():
    assert _clean_and_parse_json("") == {}
    assert _clean_and_parse_json("invalid text with no json") == {}


def test_direction_presets_coverage():
    # Verify all 8 directions (0: N to 7: NW) have valid bounding boxes
    for idx in range(8):
        assert idx in DIRECTION_PRESETS
        ymin, xmin, ymax, xmax = DIRECTION_PRESETS[idx]
        assert 0 <= ymin < ymax <= 100
        assert 0 <= xmin < xmax <= 100


def test_generate_content_dual_engine_fallback(monkeypatch):
    calls = []
    sleeps = []

    class DummyModels:
        def generate_content(self, *, model, contents, config=None):
            calls.append(model)
            if model == "gemini-2.5-pro":
                raise RuntimeError("404 Model gemini-2.5-pro not found in region")
            return {"model": model, "ok": True}

    class DummyClient:
        models = DummyModels()

    monkeypatch.setattr(vla_service.time, "sleep", lambda s: sleeps.append(s))
    monkeypatch.setattr(vla_service, "client", DummyClient())
    resp = VLAService._generate_content(
        model="gemini-2.5-pro",
        contents=["test"],
        fallback_model="gemini-2.5-flash",
    )
    assert calls == ["gemini-2.5-pro", "gemini-2.5-flash"]
    assert sleeps == []
    assert resp["model"] == "gemini-2.5-flash"


def test_generate_content_exponential_backoff_on_429(monkeypatch):
    attempts = {"count": 0}
    sleeps = []

    class DummyModels:
        def generate_content(self, *, model, contents, config=None):
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
            return {"model": model, "attempt": attempts["count"]}

    class DummyClient:
        models = DummyModels()

    monkeypatch.setattr(vla_service.time, "sleep", lambda s: sleeps.append(s))
    monkeypatch.setattr(vla_service, "client", DummyClient())
    resp = VLAService._generate_content(
        model="gemini-2.5-flash",
        contents=["test"],
        fallback_model="gemini-2.5-flash",
    )
    assert attempts["count"] == 3
    assert len(sleeps) == 2
    assert sleeps[1] >= sleeps[0]
    assert resp == {"model": "gemini-2.5-flash", "attempt": 3}


def test_resolve_engine_model_public_defaults_and_aliases():
    expected_project = (
        os.getenv("GOOGLE_CLOUD_PROJECT")
        or os.getenv("GCP_PROJECT")
        or ""
    )
    assert isinstance(USE_VERTEX_AI, bool)
    assert VERTEX_PROJECT == expected_project
    assert VERTEX_LOCATION == os.getenv("GOOGLE_CLOUD_LOCATION", "global")
    assert MODEL_PRO == os.getenv("GEMINI_PRO_MODEL", "gemini-2.5-pro")
    assert MODEL_FLASH == os.getenv("GEMINI_FLASH_MODEL", "gemini-2.5-flash")
    assert MODEL_IMAGE == os.getenv("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
    assert MODEL_IMAGE_FALLBACK == os.getenv("GEMINI_IMAGE_FALLBACK_MODEL", "gemini-2.5-flash-image")
    assert MODEL_DECISION == os.getenv("GEMINI_DECISION_MODEL", "gemini-2.5-flash-lite")

    assert resolve_engine_model("gemini-pro", MODEL_FLASH) == MODEL_PRO
    assert resolve_engine_model("gemini-2.5-pro", MODEL_FLASH) == MODEL_PRO
    assert resolve_engine_model("pro", MODEL_FLASH) == MODEL_PRO
    assert resolve_engine_model("gemini-flash", MODEL_PRO) == MODEL_FLASH
    assert resolve_engine_model("gemini-2.5-flash", MODEL_PRO) == MODEL_FLASH
    assert resolve_engine_model("gemini-2.5-flash-lite", MODEL_PRO) == MODEL_FLASH
    assert resolve_engine_model("gemini-2.0-flash", MODEL_PRO) == MODEL_FLASH
    assert resolve_engine_model("flash", MODEL_PRO) == MODEL_FLASH
    assert resolve_engine_model("gemini", MODEL_PRO) == MODEL_PRO


def test_build_thinking_config_levels():
    high_cfg = build_thinking_config(THINKING_LEVEL_HIGH)
    assert high_cfg.thinking_level.value == "HIGH"
    assert high_cfg.thinking_budget is None

    low_cfg = build_thinking_config(THINKING_LEVEL_LOW)
    assert low_cfg.thinking_level.value == "LOW"
    assert low_cfg.thinking_budget is None

    minimal_cfg = build_thinking_config(THINKING_LEVEL_MINIMAL)
    assert minimal_cfg.thinking_level.value == "MINIMAL"
    assert minimal_cfg.thinking_budget is None

    fallback_cfg = build_thinking_config("invalid")
    assert fallback_cfg.thinking_level.value == "HIGH"
    assert fallback_cfg.thinking_budget is None


def test_locate_objects_normalizes_1000_scale(monkeypatch):
    class DummyResp:
        text = '[{"object_id": "elevator", "ymin": 115, "xmin": 398, "ymax": 355, "xmax": 625}]'

    monkeypatch.setattr(vla_service, "client", object())
    monkeypatch.setattr(VLAService, "_generate_content", staticmethod(lambda **kwargs: DummyResp()))

    topo = {
        "static_anchors": [
            {"anchor_id": "elevator", "type": "architectural feature", "cardinal_direction": "N", "description": "Doors"}
        ],
        "dynamic_objects": [],
    }
    locs = VLAService.locate_objects_in_map("data:image/png;base64,iVBORw0KGgo=", topo)
    assert len(locs) == 1
    assert locs[0]["object_id"] == "elevator"
    assert locs[0]["ymin"] == 11.5
    assert locs[0]["xmin"] == 39.8
    assert locs[0]["ymax"] == 35.5
    assert locs[0]["xmax"] == 62.5

