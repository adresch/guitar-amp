"""Preset library in PostgreSQL (DATABASE_URL, e.g. postgresql://user:pass@host:5432/pocketamp)."""
from __future__ import annotations

import os

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

SCHEMA = """
CREATE TABLE IF NOT EXISTS presets (
    id          BIGSERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    song        TEXT NOT NULL DEFAULT '',
    artist      TEXT NOT NULL DEFAULT '',
    preset      JSONB NOT NULL,
    notes       TEXT NOT NULL DEFAULT '',
    tips        TEXT NOT NULL DEFAULT '',
    sources     JSONB NOT NULL DEFAULT '[]'::jsonb,
    origin      TEXT NOT NULL DEFAULT 'ai',          -- 'ai' (generated) or 'amp' (saved from the amp)
    model       TEXT NOT NULL DEFAULT '',
    request     JSONB,                               -- what was asked, for generated presets
    favorite    BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS presets_created_idx ON presets (created_at DESC);
"""

COLUMNS = "id, name, song, artist, preset, notes, tips, sources, origin, model, favorite, created_at, updated_at"
EDITABLE = {"name", "song", "artist", "preset", "notes", "tips", "favorite"}
JSON_COLUMNS = {"preset", "sources", "request"}


class Library:
    def __init__(self, url: str | None = None):
        self.url = url or os.environ.get("DATABASE_URL", "")
        if not self.url:
            raise RuntimeError("DATABASE_URL is not set")
        self.pool = ConnectionPool(self.url, min_size=1, max_size=5, open=False,
                                   kwargs={"row_factory": dict_row, "autocommit": True})

    def open(self) -> None:
        self.pool.open(wait=True, timeout=30)
        with self.pool.connection() as c:
            c.execute(SCHEMA)

    def close(self) -> None:
        self.pool.close()

    def ping(self) -> bool:
        try:
            with self.pool.connection(timeout=3) as c:
                c.execute("SELECT 1")
            return True
        except Exception:
            return False

    def list(self, q: str = "", favorites: bool = False, limit: int = 200, blocks: list[str] | None = None) -> list[dict]:
        """[q] matches the name, song, artist, notes and tips; [blocks] (keys) matches presets that use one of them."""
        where, args = [], []
        if q:
            text = "name ILIKE %s OR song ILIKE %s OR artist ILIKE %s OR notes ILIKE %s OR tips ILIKE %s"
            args += [f"%{q}%"] * 5
            if blocks:
                text += (" OR EXISTS (SELECT 1 FROM jsonb_array_elements(preset->'slots') s"
                         " WHERE s->>'block' = ANY(%s))")
                args.append(list(blocks))
            where.append(f"({text})")
        if favorites:
            where.append("favorite")
        sql = f"SELECT {COLUMNS} FROM presets"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY favorite DESC, created_at DESC LIMIT %s"
        with self.pool.connection() as c:
            return c.execute(sql, [*args, limit]).fetchall()

    def get(self, pid: int) -> dict | None:
        with self.pool.connection() as c:
            return c.execute(f"SELECT {COLUMNS} FROM presets WHERE id = %s", [pid]).fetchone()

    def add(self, **row) -> dict:
        cols = list(row)
        vals = [Jsonb(row[k]) if k in JSON_COLUMNS and row[k] is not None else row[k] for k in cols]
        sql = (f"INSERT INTO presets ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) "
               f"RETURNING {COLUMNS}")
        with self.pool.connection() as c:
            return c.execute(sql, vals).fetchone()

    def update(self, pid: int, **changes) -> dict | None:
        changes = {k: v for k, v in changes.items() if k in EDITABLE}
        if not changes:
            return self.get(pid)
        sets = ", ".join(f"{k} = %s" for k in changes) + ", updated_at = now()"
        vals = [Jsonb(v) if k in JSON_COLUMNS else v for k, v in changes.items()]
        with self.pool.connection() as c:
            return c.execute(f"UPDATE presets SET {sets} WHERE id = %s RETURNING {COLUMNS}", [*vals, pid]).fetchone()

    def delete(self, pid: int) -> bool:
        with self.pool.connection() as c:
            return c.execute("DELETE FROM presets WHERE id = %s", [pid]).rowcount > 0
