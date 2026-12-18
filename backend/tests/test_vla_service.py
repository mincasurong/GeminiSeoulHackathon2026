import pytest
import vla_service
from model_config import (
    MODEL_PRO,
    MODEL_FLASH,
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

    class DummyModels:
        def generate_content(self, *, model, contents, config=None):
            calls.append(model)
            if model == "gemini-4-neon":
                raise RuntimeError("404 Model gemini-4-neon not found in region")
            return {"model": model, "ok": True}

    class DummyClient:
        models = DummyModels()

    monkeypatch.setattr(vla_service, "client", DummyClient())
    resp = VLAService._generate_content(
        model="gemini-4-neon",
        contents=["test"],
        fallback_model="gemini-4-helium",
    )
    assert calls == ["gemini-4-neon", "gemini-4-helium"]
    assert resp["model"] == "gemini-4-helium"


def test_resolve_engine_model_neon_and_legacy_aliases():
    assert MODEL_PRO == "gemini-4-neon"
    assert MODEL_FLASH == "gemini-4-helium"

    assert resolve_engine_model("gemini-4-neon", MODEL_FLASH) == "gemini-4-neon"
    assert resolve_engine_model("neon", MODEL_FLASH) == "gemini-4-neon"
    assert resolve_engine_model("pro", MODEL_FLASH) == "gemini-4-neon"
    assert resolve_engine_model("gemini-4-helium", MODEL_PRO) == "gemini-4-helium"
    assert resolve_engine_model("helium", MODEL_PRO) == "gemini-4-helium"

    # Legacy alias compatibility
    assert resolve_engine_model("argon", MODEL_FLASH) == "gemini-4-neon"
    assert resolve_engine_model("gemini-4-argon", MODEL_FLASH) == "gemini-4-neon"
    assert resolve_engine_model("gemini-4-hydrogen", MODEL_PRO) == "gemini-4-helium"
    assert resolve_engine_model("hydrogen", MODEL_PRO) == "gemini-4-helium"
    assert resolve_engine_model("3.7-flash", MODEL_PRO) == "gemini-4-helium"
    assert resolve_engine_model("gemini-3.7-flash", MODEL_PRO) == "gemini-4-helium"
    assert resolve_engine_model("gemini-3.8-flash", MODEL_PRO) == "gemini-4-helium"
    assert resolve_engine_model("gemini-3.5-flash-lite", MODEL_PRO) == "gemini-4-helium"
    assert resolve_engine_model("gemini-3.1-flash-lite", MODEL_PRO) == "gemini-4-helium"
    assert resolve_engine_model("flash", MODEL_PRO) == "gemini-4-helium"
    assert resolve_engine_model("gemini", MODEL_PRO) == "gemini-4-neon"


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

