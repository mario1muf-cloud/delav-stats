"""Recolector de Instagram (Instagram API with Instagram Login).

Requisitos: la cuenta debe ser profesional (Empresa o Creador) y estar
autorizada en la app de Meta. Algunas métricas no salen con < 100 seguidores.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import requests

from common import ApiError, TokenExpired, day_bounds_unix, iso, num, request_json, today, utc_in

VERSION = os.environ.get("IG_GRAPH_VERSION", "v24.0")
BASE = f"https://graph.instagram.com/{VERSION}"

# Métrica de la API -> nombre en DELAV STATS
ACCOUNT_METRICS = {
    "views": "views",
    "reach": "reach",
    "accounts_engaged": "accounts_engaged",
    "total_interactions": "interactions",
    "likes": "likes",
    "comments": "comments",
    "shares": "shares",
    "saves": "saves",
    "profile_views": "profile_views",
}
MEDIA_METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions"]
DAYS_BACK = int(os.environ.get("IG_DAYS_BACK", "3"))   # repasa los últimos N días por si falló alguno
MEDIA_LIMIT = int(os.environ.get("IG_MEDIA_LIMIT", "25"))


def _get(s: requests.Session, path: str, token: str, **params) -> dict:
    try:
        return request_json(s, "GET", f"{BASE}/{path}", params={**params, "access_token": token})
    except ApiError as e:
        if "OAuthException" in str(e) and ("190" in str(e) or "expired" in str(e).lower()):
            raise TokenExpired("El token de Instagram ha caducado: vuelve a conectar la cuenta.") from e
        raise


def maybe_refresh(s: requests.Session, cred: dict) -> dict | None:
    """Los tokens largos duran 60 días; se renuevan si quedan menos de 20."""
    exp = cred.get("expires_at")
    if exp:
        left = datetime.fromisoformat(exp.replace("Z", "+00:00")) - datetime.now(timezone.utc)
        if left > timedelta(days=20):
            return None
    body = request_json(s, "GET", "https://graph.instagram.com/refresh_access_token",
                        params={"grant_type": "ig_refresh_token", "access_token": cred["access_token"]})
    return {"access_token": body["access_token"], "expires_at": utc_in(body.get("expires_in", 5184000))}


def _insights(s, token: str, metrics: list[str], **params) -> tuple[dict, list[str]]:
    """Pide varias métricas a la vez; si la API rechaza alguna, las pide de una en una."""
    def parse(body):
        out = {}
        for item in body.get("data", []):
            if "total_value" in item:
                out[item["name"]] = num(item["total_value"].get("value"))
            elif item.get("values"):
                out[item["name"]] = num(sum((v.get("value") or 0) for v in item["values"]
                                            if isinstance(v.get("value"), (int, float))))
        return out
    path = params.pop("_path")
    params.pop("_path_single", None)
    try:
        return parse(_get(s, path, token, metric=",".join(metrics), **params)), []
    except TokenExpired:
        raise
    except ApiError:
        pass
    got, skipped = {}, []
    for m in metrics:
        try:
            got.update(parse(_get(s, path, token, metric=m, **params)))
        except TokenExpired:
            raise
        except ApiError:
            skipped.append(m)
    return got, skipped


def collect(account: dict, cred: dict, s: requests.Session | None = None) -> dict:
    s = s or requests.Session()
    notes: list[str] = []
    new_cred = maybe_refresh(s, cred)
    token = (new_cred or cred)["access_token"]

    prof = _get(s, "me", token, fields="user_id,username,name,profile_picture_url,followers_count,follows_count,media_count")
    d0 = today()
    metrics: dict[str, dict[str, float]] = {iso(d0): {
        "followers": num(prof.get("followers_count")),
        "following": num(prof.get("follows_count")),
        "posts_total": num(prof.get("media_count")),
    }}

    # Métricas diarias de la cuenta (ayer y días anteriores)
    for back in range(1, DAYS_BACK + 1):
        d = d0 - timedelta(days=back)
        since, until = day_bounds_unix(d)
        got, skipped = _insights(s, token, list(ACCOUNT_METRICS), _path="me/insights",
                                 period="day", metric_type="total_value", since=since, until=until)
        if skipped and back == 1:
            notes.append("Instagram no dio: " + ", ".join(skipped))
        day = metrics.setdefault(iso(d), {})
        for api_name, ours in ACCOUNT_METRICS.items():
            if got.get(api_name) is not None:
                day[ours] = got[api_name]

    # Publicaciones recientes con sus estadísticas acumuladas
    media = _get(s, "me/media", token, limit=MEDIA_LIMIT,
                 fields="id,caption,media_type,media_product_type,permalink,timestamp,thumbnail_url,media_url,like_count,comments_count")
    posts = []
    for m in media.get("data", []):
        try:
            ins, _ = _insights(s, token, MEDIA_METRICS, _path=f"{m['id']}/insights")
        except TokenExpired:
            raise
        except ApiError:
            ins = {}
        posts.append({
            "external_id": m["id"],
            "published_at": m.get("timestamp"),
            "type": m.get("media_product_type") or m.get("media_type"),
            "title": (m.get("caption") or "").split("\n")[0],
            "url": m.get("permalink"),
            "thumbnail_url": m.get("thumbnail_url") or (m.get("media_url") if m.get("media_type") == "IMAGE" else None),
            "views": ins.get("views"),
            "reach": ins.get("reach"),
            "likes": ins.get("likes", num(m.get("like_count"))),
            "comments": ins.get("comments", num(m.get("comments_count"))),
            "shares": ins.get("shares"),
            "saves": ins.get("saved"),
        })

    return {
        "metrics": metrics,
        "posts": posts,
        "profile": {"external_id": str(prof.get("user_id") or prof.get("id") or ""),
                    "display_name": prof.get("name") or prof.get("username"),
                    "avatar_url": prof.get("profile_picture_url")},
        "credentials": new_cred,
        "derive_daily_from_totals": [],
        "notes": notes,
    }
