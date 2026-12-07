"""Recolector de TikTok (Login Kit + Display API).

TikTok no da visualizaciones diarias de la cuenta: guardamos cada día los
totales sumados de todos los vídeos y el recolector calcula la diferencia
con el día anterior (visualizaciones, likes, comentarios y compartidos del día).
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

import requests

from common import ApiError, TokenExpired, iso, num, request_json, today, utc_in

API = "https://open.tiktokapis.com/v2"
MAX_PAGES = int(os.environ.get("TIKTOK_MAX_PAGES", "15"))  # 20 vídeos por página
USER_FIELDS = "open_id,display_name,username,avatar_url,follower_count,following_count,likes_count,video_count"
VIDEO_FIELDS = "id,title,video_description,create_time,cover_image_url,share_url,view_count,like_count,comment_count,share_count"


def refresh(s: requests.Session, cred: dict) -> dict:
    """El access token dura 24 h, así que se renueva en cada ejecución."""
    if not cred.get("refresh_token"):
        raise TokenExpired("Falta el refresh token de TikTok: vuelve a conectar la cuenta.")
    body = request_json(s, "POST", f"{API}/oauth/token/", data={
        "client_key": os.environ["TIKTOK_CLIENT_KEY"],
        "client_secret": os.environ["TIKTOK_CLIENT_SECRET"],
        "grant_type": "refresh_token",
        "refresh_token": cred["refresh_token"],
    }, headers={"Content-Type": "application/x-www-form-urlencoded"})
    if "access_token" not in body:
        raise TokenExpired(f"TikTok no renovó el token ({body.get('error_description') or body.get('error')}). Vuelve a conectar la cuenta.")
    return {
        "access_token": body["access_token"],
        "refresh_token": body.get("refresh_token", cred["refresh_token"]),
        "expires_at": utc_in(body.get("expires_in", 86400)),
        "refresh_expires_at": utc_in(body.get("refresh_expires_in", 31536000)),
    }


def _check(body: dict) -> dict:
    err = body.get("error") or {}
    if err.get("code") not in (None, "", "ok"):
        if err.get("code") in ("access_token_invalid", "scope_not_authorized"):
            raise TokenExpired(f"TikTok: {err.get('message') or err.get('code')}")
        raise ApiError(f"TikTok: {err.get('code')} {err.get('message', '')}")
    return body.get("data", {})


def collect(account: dict, cred: dict, s: requests.Session | None = None) -> dict:
    s = s or requests.Session()
    new_cred = refresh(s, cred)
    auth = {"Authorization": f"Bearer {new_cred['access_token']}"}

    user = _check(request_json(s, "GET", f"{API}/user/info/", params={"fields": USER_FIELDS}, headers=auth)).get("user", {})

    videos, cursor = [], None
    for _ in range(MAX_PAGES):
        payload = {"max_count": 20}
        if cursor:
            payload["cursor"] = cursor
        data = _check(request_json(s, "POST", f"{API}/video/list/", params={"fields": VIDEO_FIELDS},
                                   json=payload, headers={**auth, "Content-Type": "application/json"}))
        videos += data.get("videos", [])
        if not data.get("has_more"):
            break
        cursor = data.get("cursor")

    def total(key):
        return float(sum((v.get(key) or 0) for v in videos))

    d = iso(today())
    metrics = {d: {
        "followers": num(user.get("follower_count")),
        "following": num(user.get("following_count")),
        "posts_total": num(user.get("video_count")),
        "likes_received_total": num(user.get("likes_count")),  # likes de todos los vídeos (dato de perfil)
        "views_total": total("view_count"),
        "likes_total": total("like_count"),
        "comments_total": total("comment_count"),
        "shares_total": total("share_count"),
    }}

    posts = [{
        "external_id": v["id"],
        "published_at": datetime.fromtimestamp(v["create_time"], timezone.utc).isoformat() if v.get("create_time") else None,
        "type": "VIDEO",
        "title": v.get("title") or (v.get("video_description") or "").split("\n")[0],
        "url": v.get("share_url"),
        "thumbnail_url": v.get("cover_image_url"),
        "views": num(v.get("view_count")),
        "likes": num(v.get("like_count")),
        "comments": num(v.get("comment_count")),
        "shares": num(v.get("share_count")),
    } for v in videos]

    notes = []
    if len(videos) >= MAX_PAGES * 20:
        notes.append(f"Solo se han leído los {len(videos)} vídeos más recientes.")

    return {
        "metrics": metrics,
        "posts": posts,
        "profile": {"external_id": user.get("open_id"), "display_name": user.get("display_name"),
                    "avatar_url": user.get("avatar_url")},
        "credentials": new_cred,
        # total acumulado -> métrica diaria que se calcula por diferencia
        "derive_daily_from_totals": [("views_total", "views"), ("likes_total", "likes"),
                                     ("comments_total", "comments"), ("shares_total", "shares")],
        "notes": notes,
    }
