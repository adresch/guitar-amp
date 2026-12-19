"""Pocket amp server: serves the web app and the song-preset API.

    GET    /api/health                 server, database and Claude status
    POST   /api/generate               {song, artist?, guitar?, notes?} -> a new library entry
    GET    /api/presets?q=&favorites=  the library
    GET    /api/presets/{id}
    POST   /api/presets                save a preset (e.g. the amp's current sound)
    PATCH  /api/presets/{id}           rename, edit notes, favorite, replace the preset
    DELETE /api/presets/{id}
    GET    /ca.pem                     the local CA to install as trusted
    GET    /                           the Flutter web app (app/build/web)

If API_TOKEN is set, every /api call needs `Authorization: Bearer <API_TOKEN>`.
"""
from __future__ import annotations

import hmac
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .catalog import Catalog
from .generator import GenerationError, Generator
from .generator import Request as GenRequest

log = logging.getLogger("pocket_amp")

WEB_DIR = Path(os.environ.get("WEB_DIR", Path(__file__).resolve().parents[2] / "app" / "build" / "web"))
CERT_DIR = Path(os.environ.get("CERT_DIR", "/certs"))


class GenerateIn(BaseModel):
    song: str = Field(min_length=1, max_length=200)
    artist: str = Field(default="", max_length=200)
    guitar: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=500)


class PresetIn(BaseModel):
    name: str = Field(default="", max_length=100)
    song: str = Field(default="", max_length=200)
    artist: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=4000)
    tips: str = Field(default="", max_length=4000)
    preset: dict


class PresetPatch(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    song: str | None = Field(default=None, max_length=200)
    artist: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    tips: str | None = Field(default=None, max_length=4000)
    favorite: bool | None = None
    preset: dict | None = None


def create_app(library=None, generator: Generator | None = None) -> FastAPI:
    catalog = Catalog.load()
    state = {"library": library, "generator": generator or Generator(catalog)}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if state["library"] is None:
            from .db import Library
            state["library"] = Library()
        state["library"].open()
        gen = state["generator"]
        log.info("model %s, effort %s, web search %s, fallbacks %s, API key %s",
                 gen.model, gen.effort or "default", gen.web_search, gen.fallbacks,
                 "set" if gen.configured else "MISSING")
        yield
        state["library"].close()

    app = FastAPI(title="Pocket amp", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")

    origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
    if origins:
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])

    token = os.environ.get("API_TOKEN", "")

    def auth(request: Request) -> None:
        if not token:
            return
        given = request.headers.get("authorization", "")
        if not hmac.compare_digest(given.encode(), f"Bearer {token}".encode()):
            raise HTTPException(401, "Missing or wrong API token")

    def lib():
        return state["library"]

    def out(row: dict | None) -> dict:
        if row is None:
            raise HTTPException(404, "No such preset")
        row = dict(row)
        for k in ("created_at", "updated_at"):
            if isinstance(row.get(k), datetime):
                row[k] = row[k].isoformat()
        row["cpu"] = catalog.cpu_cost(row["preset"]) if isinstance(row.get("preset"), dict) else 0
        return row

    @app.exception_handler(GenerationError)
    async def _gen_error(_: Request, e: GenerationError):
        return JSONResponse({"detail": str(e)}, status_code=502)

    # ------------------------------------------------------------------ API
    @app.get("/api/health")
    def health():
        gen = state["generator"]
        return {
            "ok": True,
            "database": lib().ping(),
            "claude": gen.configured,
            "model": gen.model,
            "web_search": gen.web_search,
            "auth": bool(token),
        }

    @app.get("/api/auth", dependencies=[Depends(auth)])
    def check_auth():
        return {"ok": True}

    @app.post("/api/generate", dependencies=[Depends(auth)])
    def generate(body: GenerateIn):
        gen = state["generator"]
        if not gen.configured:
            raise HTTPException(503, "The server has no Anthropic API key (set ANTHROPIC_API_KEY).")
        r = gen.generate(GenRequest(song=body.song, artist=body.artist, guitar=body.guitar, notes=body.notes))
        log.info("generated %r by %r: %s", r.song, r.artist, r.usage)
        row = lib().add(name=r.preset["name"], song=r.song, artist=r.artist, preset=r.preset, notes=r.notes,
                        tips=r.tips, sources=r.sources, origin="ai", model=r.model, request=body.model_dump())
        return {**out(row), "usage": r.usage}

    @app.get("/api/presets", dependencies=[Depends(auth)])
    def list_presets(q: str = "", favorites: bool = False):
        return [out(r) for r in lib().list(q.strip(), favorites)]

    @app.get("/api/presets/{pid}", dependencies=[Depends(auth)])
    def get_preset(pid: int):
        return out(lib().get(pid))

    @app.post("/api/presets", dependencies=[Depends(auth)], status_code=201)
    def add_preset(body: PresetIn):
        preset, _ = catalog.normalize(body.preset, strict=False)
        if not preset["slots"]:
            raise HTTPException(422, "The preset has no blocks this server knows")
        row = lib().add(name=body.name.strip() or preset["name"], song=body.song.strip(), artist=body.artist.strip(),
                        preset=preset, notes=body.notes, tips=body.tips, origin="amp")
        return out(row)

    @app.patch("/api/presets/{pid}", dependencies=[Depends(auth)])
    def patch_preset(pid: int, body: PresetPatch):
        changes = body.model_dump(exclude_none=True)
        if "preset" in changes:
            changes["preset"], _ = catalog.normalize(changes["preset"], strict=False)
        return out(lib().update(pid, **changes))

    @app.delete("/api/presets/{pid}", dependencies=[Depends(auth)], status_code=204)
    def delete_preset(pid: int):
        if not lib().delete(pid):
            raise HTTPException(404, "No such preset")

    # ------------------------------------------------------------------ certificate and web app
    @app.get("/ca.pem", include_in_schema=False)
    def ca():
        p = CERT_DIR / "ca.pem"
        if not p.exists():
            raise HTTPException(404, "No local CA (custom certificates in use)")
        return FileResponse(p, media_type="application/x-pem-file", filename="pocket-amp-ca.pem")

    if (WEB_DIR / "index.html").exists():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    else:
        log.warning("no web app in %s; only the API is served", WEB_DIR)

    return app
