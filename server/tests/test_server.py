"""Server tests with an in-memory library: python -m pytest server/tests"""
from __future__ import annotations

import itertools

import pytest
from fastapi.testclient import TestClient

from app.catalog import Catalog
from app.main import NO_DB, create_app


# ---------------------------------------------------------------- fakes
class MemoryLibrary:
    def __init__(self):
        self.rows: dict[int, dict] = {}
        self.ids = itertools.count(1)

    def open(self): ...
    def close(self): ...
    def ping(self): return True

    def list(self, q="", favorites=False, limit=200, blocks=None):
        def hit(r):
            text = " ".join([r["name"], r["song"], r["artist"], r["notes"], r["tips"]]).lower()
            used = {s["block"] for s in r["preset"]["slots"]}
            return q.lower() in text or bool(used & set(blocks or ()))
        rows = [r for r in self.rows.values() if (not q or hit(r)) and (not favorites or r["favorite"])]
        return sorted(rows, key=lambda r: -r["id"])

    def get(self, pid): return self.rows.get(pid)

    def add(self, **row):
        pid = next(self.ids)
        full = {"id": pid, "song": "", "artist": "", "notes": "", "tips": "", "sources": [], "origin": "ai",
                "model": "", "favorite": False, "created_at": None, "updated_at": None, **row}
        full.pop("request", None)
        self.rows[pid] = full
        return full

    def update(self, pid, **changes):
        if pid not in self.rows:
            return None
        self.rows[pid].update(changes)
        return self.rows[pid]

    def delete(self, pid): return self.rows.pop(pid, None) is not None


GOOD = {
    "song": "Sultans of Swing", "artist": "Dire Straits", "name": "Sultans of Swing",
    "tempo_bpm": 148, "level_db": 0,
    "slots": [
        {"block": "dyn.comp", "enabled": True, "params": [{"key": "sustain", "value": 3}]},
        {"block": "amp.ranchero57", "enabled": True, "params": [{"key": "volume", "value": 4.5}, {"key": "tone", "value": 7}]},
        {"block": "cab.ir", "enabled": True, "params": [{"key": "cab", "value": 3}]},
        {"block": "rev.plate", "enabled": True, "params": [{"key": "mix", "value": 15}]},
    ],
    "notes": "Strat into a clean Fender-style combo.", "tips": "Neck and middle pickups together, fingerpicked.",
}


@pytest.fixture
def catalog():
    return Catalog.load()


# ---------------------------------------------------------------- catalog
def test_normalize_fills_defaults_and_clamps(catalog):
    p, errors = catalog.normalize({"name": "x" * 40, "tempo_bpm": 999, "slots": [
        {"block": "amp.albion", "enabled": True, "params": [{"key": "drive", "value": 42}]}]}, strict=True)
    assert errors == []
    assert len(p["name"]) == 23 and p["tempo_bpm"] == 300
    amp = p["slots"][0]["params"]
    assert amp["drive"] == 10 and amp["bass"] == 5      # clamped, default filled in


def test_normalize_reports_chain_limits(catalog):
    slots = [{"block": "amp.albion", "params": []}, {"block": "amp.velvet", "params": []},
             {"block": "rev.spring", "params": []}, {"block": "rev.hall", "params": []},
             {"block": "rev.plate", "params": []}, {"block": "cab.ir", "params": []}]
    _, errors = catalog.normalize({"slots": slots}, strict=True)
    assert any("more than one amp" in e for e in errors)
    assert any("CPU" in e for e in errors)


def test_normalize_unknown_strict_vs_lenient(catalog):
    data = {"slots": [{"block": "fx.unknown", "params": []},
                      {"block": "drv.boost", "params": {"gain": 3, "bogus": 1}}]}
    _, errors = catalog.normalize(data, strict=True)
    assert len(errors) == 2
    p, _ = catalog.normalize(data, strict=False)
    assert [s["block"] for s in p["slots"]] == ["drv.boost"]


def test_cab_ir_file_kept_from_amp_but_not_from_claude(catalog):
    data = {"slots": [{"block": "cab.ir", "params": {"ir": 1234}}]}
    lenient, _ = catalog.normalize(data, strict=False)
    strict, _ = catalog.normalize(data, strict=True)
    assert lenient["slots"][0]["params"]["ir"] == 1234
    assert strict["slots"][0]["params"]["ir"] == 0


# ---------------------------------------------------------------- API
@pytest.fixture
def api(monkeypatch):
    monkeypatch.delenv("API_TOKEN", raising=False)
    with TestClient(create_app(library=MemoryLibrary())) as t:
        yield t


def test_api_library(api):
    assert api.get("/api/health").json() == {"ok": True, "database": True, "auth": False}
    body = {"preset": GOOD, "name": GOOD["name"], "song": GOOD["song"], "artist": GOOD["artist"],
            "notes": GOOD["notes"], "tips": GOOD["tips"], "origin": "ai", "model": "claude-opus-5-5",
            "sources": [{"title": "Rig rundown", "url": "https://example.com/rig"}]}
    r = api.post("/api/presets", json=body)
    assert r.status_code == 201, r.text
    entry = r.json()
    assert entry["id"] == 1 and entry["origin"] == "ai" and entry["cpu"] > 0
    assert entry["model"] == "claude-opus-5-5" and entry["sources"][0]["url"] == "https://example.com/rig"
    assert entry["preset"]["slots"][1]["params"]["tone"] == 7      # Claude's list form, stored as a dict
    assert [e["name"] for e in api.get("/api/presets").json()] == ["Sultans of Swing"]
    assert api.get("/api/presets?q=dire").json()[0]["id"] == 1
    assert len(api.get("/api/presets?q=fender-style").json()) == 1           # in the notes
    assert len(api.get("/api/presets?q=RANCHERO").json()) == 1               # the amp's name
    assert len(api.get("/api/presets?q=plate").json()) == 1                  # any block, bypassed or not
    assert api.get("/api/presets?q=velvet").json() == []
    assert api.patch("/api/presets/1", json={"favorite": True}).json()["favorite"] is True
    assert api.delete("/api/presets/1").status_code == 204
    assert api.get("/api/presets/1").status_code == 404
    assert api.post("/api/presets", json={**body, "origin": "robot"}).status_code == 422
    assert api.post("/api/generate", json={"song": "x"}).status_code in (404, 405)   # generation is in the app now


def test_api_without_database(monkeypatch):
    monkeypatch.delenv("API_TOKEN", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    for lib in (None, NO_DB):                     # nothing configured, or explicitly none
        with TestClient(create_app(library=lib)) as t:
            assert t.get("/api/health").json() == {"ok": True, "database": False, "auth": False}
            r = t.get("/api/presets")
            assert r.status_code == 503 and "no database" in r.json()["detail"]


def test_api_save_from_amp(api):
    preset = {"name": "My tone", "tempo_bpm": 100, "level_db": -2,
              "slots": [{"block": "amp.velvet", "enabled": True, "params": {"gain": 6}}]}
    r = api.post("/api/presets", json={"preset": preset, "song": "Riff"})
    assert r.status_code == 201
    assert r.json()["origin"] == "amp" and r.json()["preset"]["slots"][0]["params"]["gain"] == 6
    assert api.post("/api/presets", json={"preset": {"slots": []}}).status_code == 422


def test_api_token(monkeypatch):
    monkeypatch.setenv("API_TOKEN", "s3cret")
    with TestClient(create_app(library=MemoryLibrary())) as t:
        assert t.get("/api/health").status_code == 200          # health stays open
        assert t.get("/api/presets").status_code == 401
        assert t.get("/api/presets", headers={"Authorization": "Bearer s3cret"}).status_code == 200


def test_tls_certificates(tmp_path, monkeypatch):
    from cryptography import x509
    from app.tls import ensure_certificates
    monkeypatch.setenv("TLS_HOSTS", "192.168.1.20,tower.local")
    cert, key, ca = ensure_certificates(tmp_path)
    leaf = x509.load_pem_x509_certificate(cert.read_bytes())
    san = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "tower.local" in san.get_values_for_type(x509.DNSName)
    assert [str(i) for i in san.get_values_for_type(x509.IPAddress)] == ["127.0.0.1", "192.168.1.20"]
    first = cert.read_bytes()
    ensure_certificates(tmp_path)
    assert cert.read_bytes() == first                     # unchanged hosts: not re-issued
    monkeypatch.setenv("TLS_HOSTS", "192.168.1.21")
    ensure_certificates(tmp_path)
    assert cert.read_bytes() != first and ca.exists()     # new host: re-issued, same CA
