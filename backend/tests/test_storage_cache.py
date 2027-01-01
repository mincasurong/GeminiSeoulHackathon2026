import io
import json
import tempfile
import os
import urllib.request
from fastapi.testclient import TestClient

import storage
from main import app


class _FakeResp:
    def __init__(self, payload: dict, status: int = 200):
        self._body = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_api_health_and_health_return_200():
    client = TestClient(app)
    for path in ("/health", "/healthz", "/api/health"):
        res = client.get(path)
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "healthy"
        assert "nodes_count" in body


def test_firestore_users_ttl_cache_avoids_repeated_scans(monkeypatch):
    storage.invalidate_firestore_users_cache()
    calls = {"list": 0, "write": 0}

    def fake_urlopen(req, timeout=4.0):
        if req.get_method() == "PATCH":
            calls["write"] += 1
            return _FakeResp({"ok": True}, 200)
        calls["list"] += 1
        return _FakeResp(
            {
                "documents": [
                    {
                        "fields": {
                            "email": {"stringValue": "alice@realdomain.org"},
                            "name": {"stringValue": "Alice"},
                            "role": {"stringValue": "user"},
                            "is_admin": {"booleanValue": False},
                            "workspace_id": {"stringValue": "alice_realdomain_org"},
                            "tier": {"stringValue": "free"},
                            "login_count": {"integerValue": "2"},
                            "last_login": {"stringValue": "2026-12-27T00:00:00+00:00"},
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(storage, "_get_gcp_access_token", lambda: "fake-token")
    monkeypatch.setattr(storage.urllib.request, "urlopen", fake_urlopen)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_path = os.path.join(tmpdir, "cache_test.db")
        ws = storage.WorkspaceStore(db_path=db_path)

        # First call scans Firestore once; next 20 calls hit in-memory TTL cache (0 extra reads)
        u1 = ws.list_users()
        for _ in range(20):
            u_next = ws.list_users()
            assert len(u_next) == len(u1)

        assert calls["list"] == 1
        assert any(u["email"] == "alice@realdomain.org" for u in u1)

        # Write-through upsert updates cache without triggering a full collection re-scan
        ws.upsert_user("bob@realdomain.org", name="Bob", sync_firestore=True)
        assert calls["write"] == 1
        u_after = ws.list_users()
        assert calls["list"] == 1
        assert any(u["email"] == "bob@realdomain.org" for u in u_after)

        # Tier update invalidates local snapshot cleanly and stays reflected
        ws.set_workspace_tier("bob_realdomain_org", "pro")
        u_tier = ws.list_users()
        bob = next(u for u in u_tier if u["email"] == "bob@realdomain.org")
        assert bob["tier"] == "pro"
        assert calls["list"] == 1

        # Explicit force_refresh / cache invalidation re-fetches from Firestore
        ws.invalidate_users_cache(clear_firestore=True)
        ws.list_users()
        assert calls["list"] == 2

    storage.invalidate_firestore_users_cache()


def test_firestore_cache_returns_stale_on_transient_error(monkeypatch):
    storage.invalidate_firestore_users_cache()

    def ok_urlopen(req, timeout=4.0):
        return _FakeResp(
            {
                "documents": [
                    {
                        "fields": {
                            "email": {"stringValue": "cached@realdomain.org"},
                            "name": {"stringValue": "Cached"},
                            "role": {"stringValue": "user"},
                            "is_admin": {"booleanValue": False},
                            "workspace_id": {"stringValue": "cached_realdomain_org"},
                            "tier": {"stringValue": "free"},
                            "login_count": {"integerValue": "1"},
                            "last_login": {"stringValue": "2026-12-27T00:00:00+00:00"},
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(storage, "_get_gcp_access_token", lambda: "fake-token")
    monkeypatch.setattr(storage.urllib.request, "urlopen", ok_urlopen)
    first = storage._fetch_users_from_firestore(force_refresh=True)
    assert len(first) == 1

    def fail_urlopen(req, timeout=4.0):
        raise OSError("Firestore temporarily unavailable")

    monkeypatch.setattr(storage.urllib.request, "urlopen", fail_urlopen)
    stale = storage._fetch_users_from_firestore(force_refresh=True)
    assert len(stale) == 1
    assert stale[0]["email"] == "cached@realdomain.org"

    storage.invalidate_firestore_users_cache()
