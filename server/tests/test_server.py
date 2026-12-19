"""Server tests with a fake Claude client and an in-memory library: python -m pytest server/tests"""
from __future__ import annotations

import itertools
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app.catalog import Catalog
from app.generator import Generator
from app.main import create_app


# ---------------------------------------------------------------- fakes
def tool_call(data: dict, cid: str = "toolu_1"):
    return NS(type="tool_use", name="submit_preset", id=cid, input=data)


def message(*blocks, stop="tool_use"):
    usage = NS(input_tokens=100, output_tokens=50, cache_read_input_tokens=0, cache_creation_input_tokens=0,
               server_tool_use=NS(web_search_requests=1))
    return NS(content=list(blocks), stop_reason=stop, usage=usage, model="claude-opus-5-5")


class FakeClient:
    """Returns the queued responses in order and records each request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls: list[dict] = []
        self.messages = NS(create=self._create)
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kw):
        self.calls.append({**kw, "messages": list(kw["messages"])})
        return self.responses.pop(0)


class MemoryLibrary:
    def __init__(self):
        self.rows: dict[int, dict] = {}
        self.ids = itertools.count(1)

    def open(self): ...
    def close(self): ...
    def ping(self): return True

    def list(self, q="", favorites=False, limit=200):
        rows = [r for r in self.rows.values() if (not q or q.lower() in (r["name"] + r["song"] + r["artist"]).lower())
                and (not favorites or r["favorite"])]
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
def test_describe_lists_blocks_without_file_blocks(catalog):
    text = catalog.describe()
    assert "`amp.albion`" in text and "`rev.hall`" in text
    assert "amp.capture" not in text            # needs an uploaded capture
    assert "`ir`" not in text                   # file references are never offered
    assert "0=Clean" in text                    # choice labels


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


# ---------------------------------------------------------------- generator
def test_generate_happy_path(catalog):
    client = FakeClient(message(tool_call(GOOD)))
    r = Generator(catalog, client).generate(__import__("app.generator", fromlist=["Request"]).Request(song="sultans"))
    assert r.preset["name"] == "Sultans of Swing"
    assert r.artist == "Dire Straits"
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["fallbacks"] == "default"
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    names = [t.get("name") for t in call["tools"]]
    assert names == ["web_search", "submit_preset"]
    assert call["tools"][1]["strict"] is True


def test_generate_fixes_refused_chain(catalog):
    from app.generator import Request
    bad = {**GOOD, "slots": GOOD["slots"] + [{"block": "amp.albion", "enabled": False, "params": []}]}
    client = FakeClient(message(tool_call(bad, "t1")), message(tool_call(GOOD, "t2")))
    r = Generator(catalog, client).generate(Request(song="sultans"))
    assert len(client.calls) == 2
    feedback = client.calls[1]["messages"][-1]["content"][0]
    assert feedback["type"] == "tool_result" and feedback["is_error"] and "more than one amp" in feedback["content"]
    assert len(r.preset["slots"]) == 4


def test_generate_resumes_pause_and_nudges_text_answer(catalog):
    from app.generator import Request
    search = NS(type="web_search_tool_result", content=[NS(url="https://example.com/rig", title="Rig rundown")])
    client = FakeClient(message(search, stop="pause_turn"),
                        message(NS(type="text", text="Here it is"), stop="end_turn"),
                        message(tool_call(GOOD)))
    r = Generator(catalog, client).generate(Request(song="sultans"))
    assert len(client.calls) == 3
    assert client.calls[2]["messages"][-1] == {"role": "user", "content": "Please call submit_preset with the preset now."}
    assert r.sources == [{"title": "Rig rundown", "url": "https://example.com/rig"}]
    assert r.usage["web_searches"] == 3


def test_generate_refusal(catalog):
    from app.generator import GenerationError, Request
    client = FakeClient(message(stop="refusal"))
    with pytest.raises(GenerationError):
        Generator(catalog, client).generate(Request(song="x"))


def test_no_fallbacks_for_other_models(catalog, monkeypatch):
    monkeypatch.setenv("CLAUDE_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("WEB_SEARCH", "false")
    from app.generator import Request
    client = FakeClient(message(tool_call(GOOD)))
    g = Generator(catalog, client)
    g.generate(Request(song="x"))
    assert "fallbacks" not in client.calls[0]
    assert [t["name"] for t in client.calls[0]["tools"]] == ["submit_preset"]


# ---------------------------------------------------------------- API
@pytest.fixture
def api(catalog, monkeypatch):
    monkeypatch.delenv("API_TOKEN", raising=False)
    client = FakeClient(message(tool_call(GOOD)))
    app = create_app(library=MemoryLibrary(), generator=Generator(catalog, client))
    with TestClient(app) as t:
        yield t


def test_api_generate_and_library(api):
    assert api.get("/api/health").json()["claude"] is True
    r = api.post("/api/generate", json={"song": "Sultans of Swing"})
    assert r.status_code == 200, r.text
    entry = r.json()
    assert entry["id"] == 1 and entry["origin"] == "ai" and entry["cpu"] > 0
    assert [e["name"] for e in api.get("/api/presets").json()] == ["Sultans of Swing"]
    assert api.get("/api/presets?q=dire").json()[0]["id"] == 1
    assert api.patch("/api/presets/1", json={"favorite": True}).json()["favorite"] is True
    assert api.delete("/api/presets/1").status_code == 204
    assert api.get("/api/presets/1").status_code == 404


def test_api_save_from_amp(api):
    preset = {"name": "My tone", "tempo_bpm": 100, "level_db": -2,
              "slots": [{"block": "amp.velvet", "enabled": True, "params": {"gain": 6}}]}
    r = api.post("/api/presets", json={"preset": preset, "song": "Riff"})
    assert r.status_code == 201
    assert r.json()["origin"] == "amp" and r.json()["preset"]["slots"][0]["params"]["gain"] == 6
    assert api.post("/api/presets", json={"preset": {"slots": []}}).status_code == 422


def test_api_token(catalog, monkeypatch):
    monkeypatch.setenv("API_TOKEN", "s3cret")
    app = create_app(library=MemoryLibrary(), generator=Generator(catalog, FakeClient()))
    with TestClient(app) as t:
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
