"""Acceso a Supabase a través de su API REST (PostgREST) con la service_role key.

Solo depende de `requests`, así no hay que instalar el SDK de Supabase.
"""
from __future__ import annotations

import os
from typing import Any, Iterable

import requests


class DB:
    def __init__(self, url: str | None = None, key: str | None = None, session: requests.Session | None = None):
        self.url = (url or os.environ["SUPABASE_URL"]).rstrip("/") + "/rest/v1"
        key = key or os.environ["SUPABASE_SERVICE_KEY"]
        self.s = session or requests.Session()
        self.s.headers.update({
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        })

    # ---------- genéricos ----------
    def select(self, table: str, **params: str) -> list[dict]:
        r = self.s.get(f"{self.url}/{table}", params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    def upsert(self, table: str, rows: Iterable[dict] | dict, on_conflict: str, returning: bool = False) -> list[dict]:
        rows = [rows] if isinstance(rows, dict) else list(rows)
        if not rows:
            return []
        prefer = "resolution=merge-duplicates," + ("return=representation" if returning else "return=minimal")
        r = self.s.post(
            f"{self.url}/{table}",
            params={"on_conflict": on_conflict},
            json=rows,
            headers={"Prefer": prefer},
            timeout=60,
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Supabase {table}: {r.status_code} {r.text[:300]}")
        return r.json() if returning else []

    def update(self, table: str, match: dict[str, Any], values: dict) -> None:
        params = {k: f"eq.{v}" for k, v in match.items()}
        r = self.s.patch(f"{self.url}/{table}", params=params, json=values, timeout=30)
        if r.status_code >= 400:
            raise RuntimeError(f"Supabase {table}: {r.status_code} {r.text[:300]}")

    def insert(self, table: str, row: dict, returning: bool = True) -> list[dict]:
        r = self.s.post(f"{self.url}/{table}", json=row,
                        headers={"Prefer": "return=representation" if returning else "return=minimal"}, timeout=30)
        if r.status_code >= 400:
            raise RuntimeError(f"Supabase {table}: {r.status_code} {r.text[:300]}")
        return r.json() if returning else []

    # ---------- específicos ----------
    def accounts_with_credentials(self) -> list[dict]:
        return self.select("accounts", select="*,credentials(*)", active="eq.true", order="platform,handle")

    def ensure_account(self, platform: str, handle: str, **extra) -> dict:
        row = {"platform": platform, "handle": handle, **extra}
        return self.upsert("accounts", row, on_conflict="platform,handle", returning=True)[0]

    def save_credentials(self, account_id: int, **values) -> None:
        self.upsert("credentials", {"account_id": account_id, **values}, on_conflict="account_id")

    def save_metrics(self, account_id: int, by_date: dict[str, dict[str, float]]) -> int:
        rows = [
            {"account_id": account_id, "date": d, "metric": m, "value": v, "source": "api"}
            for d, metrics in by_date.items() for m, v in metrics.items() if v is not None
        ]
        self.upsert("metrics", rows, on_conflict="account_id,date,metric")
        return len(rows)

    def latest_metric_before(self, account_id: int, metric: str, before_date: str) -> dict | None:
        rows = self.select("metrics", select="date,value", account_id=f"eq.{account_id}",
                           metric=f"eq.{metric}", date=f"lt.{before_date}", order="date.desc", limit="1")
        return rows[0] if rows else None

    def save_posts(self, account_id: int, date: str, posts: list[dict]) -> int:
        if not posts:
            return 0
        meta = [{
            "account_id": account_id,
            "external_id": p["external_id"],
            "published_at": p.get("published_at"),
            "type": p.get("type"),
            "title": (p.get("title") or "")[:300],
            "url": p.get("url"),
            "thumbnail_url": p.get("thumbnail_url"),
        } for p in posts]
        saved = self.upsert("posts", meta, on_conflict="account_id,external_id", returning=True)
        ids = {row["external_id"]: row["id"] for row in saved}
        stats = []
        for p in posts:
            pid = ids.get(p["external_id"])
            if pid is None:
                continue
            stats.append({"post_id": pid, "date": date, **{k: p.get(k) for k in
                          ("views", "reach", "likes", "comments", "shares", "saves")}})
        self.upsert("post_metrics", stats, on_conflict="post_id,date")
        return len(stats)
