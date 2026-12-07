"""Utilidades compartidas por los recolectores."""
from __future__ import annotations

import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests


def _load_env() -> None:
    """Lee collector/.env si existe (en GitHub Actions se usan los Secrets)."""
    p = Path(__file__).with_name(".env")
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()

TZ = ZoneInfo(os.environ.get("DELAV_TZ", "Europe/Madrid"))


class ApiError(RuntimeError):
    """Error de una API externa con un mensaje legible para el panel."""


class TokenExpired(ApiError):
    """El token ya no sirve: hay que volver a conectar la cuenta."""


def today() -> date:
    return datetime.now(TZ).date()


def iso(d: date) -> str:
    return d.isoformat()


def day_bounds_unix(d: date) -> tuple[int, int]:
    """Inicio y fin (unix) de un día en la zona horaria de DELAV."""
    start = datetime(d.year, d.month, d.day, tzinfo=TZ)
    end = start + timedelta(days=1)
    return int(start.timestamp()), int(end.timestamp())


def utc_in(seconds: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=int(seconds))).isoformat()


def request_json(session: requests.Session, method: str, url: str, retries: int = 3, **kw) -> dict:
    """Petición con reintentos para errores temporales (429/5xx)."""
    kw.setdefault("timeout", 30)
    last = None
    for attempt in range(retries):
        r = session.request(method, url, **kw)
        if r.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
            time.sleep(2 ** attempt * 3)
            last = r
            continue
        try:
            body = r.json()
        except ValueError:
            body = {"raw": r.text[:300]}
        if r.status_code >= 400:
            raise ApiError(f"HTTP {r.status_code} en {url.split('?')[0]}: {str(body)[:300]}")
        return body
    raise ApiError(f"HTTP {last.status_code if last else '?'} tras {retries} intentos en {url}")


def num(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None
