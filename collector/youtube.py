"""Recolector de YouTube (YouTube Data API v3 + YouTube Analytics API v2)."""
from __future__ import annotations

import os
import re
from datetime import timedelta

import requests

from common import ApiError, TokenExpired, iso, num, request_json, today, utc_in

DATA = "https://www.googleapis.com/youtube/v3"
ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
DAYS_BACK = int(os.environ.get("YT_DAYS_BACK", "7"))   # Analytics tarda 2-3 días en consolidar
VIDEO_LIMIT = int(os.environ.get("YT_VIDEO_LIMIT", "25"))
ANALYTICS_METRICS = {
    "views": "views",
    "estimatedMinutesWatched": "watch_minutes",
    "likes": "likes",
    "comments": "comments",
    "shares": "shares",
    "subscribersGained": "followers_gained",
    "subscribersLost": "followers_lost",
}


def _seconds(iso_duration: str) -> int:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso_duration or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def refresh(s: requests.Session, cred: dict) -> dict:
    if not cred.get("refresh_token"):
        raise TokenExpired("Falta el refresh token de YouTube: vuelve a conectar el canal.")
    try:
        body = request_json(s, "POST", "https://oauth2.googleapis.com/token", data={
            "client_id": os.environ["GOOGLE_CLIENT_ID"],
            "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
            "grant_type": "refresh_token",
            "refresh_token": cred["refresh_token"],
        })
    except ApiError as e:
        if "invalid_grant" in str(e):
            raise TokenExpired("Google ha revocado el acceso (¿app en modo 'Prueba'? caduca a los 7 días). "
                               "Vuelve a conectar el canal.") from e
        raise
    return {"access_token": body["access_token"], "expires_at": utc_in(body.get("expires_in", 3600))}


def collect(account: dict, cred: dict, s: requests.Session | None = None) -> dict:
    s = s or requests.Session()
    new_cred = refresh(s, cred)
    auth = {"Authorization": f"Bearer {new_cred['access_token']}"}

    ch = request_json(s, "GET", f"{DATA}/channels", headers=auth,
                      params={"part": "snippet,statistics,contentDetails", "mine": "true"}).get("items", [])
    if not ch:
        raise ApiError("Esta cuenta de Google no tiene canal de YouTube.")
    ch = ch[0]
    st = ch.get("statistics", {})
    d0 = today()
    metrics: dict[str, dict[str, float]] = {iso(d0): {
        "followers": None if st.get("hiddenSubscriberCount") else num(st.get("subscriberCount")),
        "views_total": num(st.get("viewCount")),
        "posts_total": num(st.get("videoCount")),
    }}

    # Datos diarios de Analytics
    rep = request_json(s, "GET", ANALYTICS, headers=auth, params={
        "ids": "channel==MINE",
        "startDate": iso(d0 - timedelta(days=DAYS_BACK)),
        "endDate": iso(d0 - timedelta(days=1)),
        "metrics": ",".join(ANALYTICS_METRICS),
        "dimensions": "day",
        "sort": "day",
    })
    cols = [c["name"] for c in rep.get("columnHeaders", [])]
    for row in rep.get("rows", []) or []:
        rec = dict(zip(cols, row))
        day = metrics.setdefault(rec["day"], {})
        for api_name, ours in ANALYTICS_METRICS.items():
            if api_name in rec:
                day[ours] = num(rec[api_name])
        day["interactions"] = sum(day.get(k) or 0 for k in ("likes", "comments", "shares"))

    # Vídeos recientes
    uploads = ch.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
    posts = []
    if uploads:
        items = request_json(s, "GET", f"{DATA}/playlistItems", headers=auth, params={
            "part": "contentDetails", "playlistId": uploads, "maxResults": min(VIDEO_LIMIT, 50)}).get("items", [])
        ids = [i["contentDetails"]["videoId"] for i in items]
        if ids:
            vids = request_json(s, "GET", f"{DATA}/videos", headers=auth, params={
                "part": "snippet,statistics,contentDetails", "id": ",".join(ids)}).get("items", [])
            for v in vids:
                sn, vs = v.get("snippet", {}), v.get("statistics", {})
                secs = _seconds(v.get("contentDetails", {}).get("duration", ""))
                posts.append({
                    "external_id": v["id"],
                    "published_at": sn.get("publishedAt"),
                    "type": "SHORT" if 0 < secs <= 180 else "VIDEO",  # aproximación: Shorts hasta 3 min
                    "title": sn.get("title"),
                    "url": f"https://www.youtube.com/watch?v={v['id']}",
                    "thumbnail_url": (sn.get("thumbnails", {}).get("medium") or {}).get("url"),
                    "views": num(vs.get("viewCount")),
                    "likes": num(vs.get("likeCount")),
                    "comments": num(vs.get("commentCount")),
                })

    return {
        "metrics": metrics,
        "posts": posts,
        "profile": {"external_id": ch["id"], "display_name": ch.get("snippet", {}).get("title"),
                    "avatar_url": (ch.get("snippet", {}).get("thumbnails", {}).get("default") or {}).get("url")},
        "credentials": new_cred,
        "derive_daily_from_totals": [],
        "notes": [],
    }
