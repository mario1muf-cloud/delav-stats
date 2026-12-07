"""Pruebas sin conexión: simulan las respuestas de las APIs y de Supabase.

Ejecutar desde la raíz del repo:  python -m pytest tests -q   (o  python tests/test_collectors.py)
"""
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "collector"))
os.environ.update({"TIKTOK_CLIENT_KEY": "k", "TIKTOK_CLIENT_SECRET": "s",
                   "GOOGLE_CLIENT_ID": "g", "GOOGLE_CLIENT_SECRET": "gs"})

import instagram  # noqa: E402
import run  # noqa: E402
import tiktok  # noqa: E402
import youtube  # noqa: E402
from common import TokenExpired, iso, today  # noqa: E402


class Resp:
    def __init__(self, status, body):
        self.status_code, self._b = status, body
        self.text = json.dumps(body)

    def json(self):
        return self._b


class FakeSession:
    """Devuelve la primera respuesta cuya clave aparezca en la URL (+ parámetro 'metric' si lo hay)."""
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def request(self, method, url, **kw):
        key = url + " " + str((kw.get("params") or {}).get("metric", ""))
        self.calls.append((method, key))
        for frag, resp in self.routes:
            if frag in key:
                return Resp(*resp) if isinstance(resp, tuple) else Resp(200, resp)
        raise AssertionError(f"Ruta no simulada: {method} {key}")


# ------------------------------------------------------------------ Instagram
def test_instagram_collect_and_metric_fallback():
    instagram.DAYS_BACK = 2
    s = FakeSession([
        ("refresh_access_token", {"access_token": "NEW", "expires_in": 5184000}),
        ("/me/insights views,reach", (400, {"error": {"message": "(#100) metric[8] must be one of…", "type": "OAuthException", "code": 100}})),
        ("/me/insights profile_views", (400, {"error": {"message": "unsupported", "code": 100}})),
        ("/me/insights views", {"data": [{"name": "views", "total_value": {"value": 1200}}]}),
        ("/me/insights reach", {"data": [{"name": "reach", "total_value": {"value": 800}}]}),
        ("/me/insights total_interactions", {"data": [{"name": "total_interactions", "total_value": {"value": 95}}]}),
        ("/me/insights", {"data": []}),
        ("/me/media", {"data": [{"id": "m1", "caption": "Adelanto MIGAJAS\nlink en bio", "media_type": "VIDEO",
                                 "media_product_type": "REELS", "permalink": "https://ig/p/m1", "timestamp": "2026-12-01T19:00:00+0000",
                                 "thumbnail_url": "https://t/1.jpg", "like_count": 50, "comments_count": 4}]}),
        ("m1/insights", {"data": [{"name": "views", "values": [{"value": 5000}]}, {"name": "saved", "values": [{"value": 30}]},
                                  {"name": "reach", "values": [{"value": 3100}]}]}),
        ("/me ", {"user_id": "1784", "username": "delav.records", "name": "DE LA V Records",
                  "followers_count": 1900, "follows_count": 300, "media_count": 120}),
    ])
    cred = {"access_token": "OLD", "expires_at": (today() + timedelta(days=5)).isoformat() + "T00:00:00+00:00"}
    r = instagram.collect({"handle": "delav.records"}, cred, s)
    assert r["credentials"]["access_token"] == "NEW"  # se renovó al quedar < 20 días
    assert r["metrics"][iso(today())]["followers"] == 1900
    y = r["metrics"][iso(today() - timedelta(days=1))]
    assert y == {"views": 1200, "reach": 800, "interactions": 95}
    assert "profile_views" in r["notes"][0]
    p = r["posts"][0]
    assert (p["views"], p["saves"], p["likes"], p["title"]) == (5000, 30, 50, "Adelanto MIGAJAS")


def test_instagram_expired_token():
    s = FakeSession([("/me", (400, {"error": {"message": "Error validating access token: Session has expired",
                                              "type": "OAuthException", "code": 190}}))])
    cred = {"access_token": "X", "expires_at": "2099-01-01T00:00:00+00:00"}
    try:
        instagram.collect({}, cred, s)
    except TokenExpired:
        return
    raise AssertionError("debería lanzar TokenExpired")


# ------------------------------------------------------------------ TikTok
def test_tiktok_collect_paginates_and_totals():
    pages = iter([
        {"data": {"videos": [{"id": "v1", "title": "SoLA", "create_time": 1764600000, "view_count": 1000, "like_count": 100,
                              "comment_count": 5, "share_count": 7, "share_url": "u1"}], "has_more": True, "cursor": 1},
                  "error": {"code": "ok"}},
        {"data": {"videos": [{"id": "v2", "video_description": "detrás de cámaras", "create_time": 1764700000,
                              "view_count": 500, "like_count": 40, "comment_count": 2, "share_count": 1}], "has_more": False},
         "error": {"code": "ok"}},
    ])

    class S(FakeSession):
        def request(self, method, url, **kw):
            if "video/list" in url:
                return Resp(200, next(pages))
            return super().request(method, url, **kw)

    s = S([
        ("oauth/token", {"access_token": "A2", "refresh_token": "R2", "expires_in": 86400, "refresh_expires_in": 31536000}),
        ("user/info", {"data": {"user": {"open_id": "o1", "display_name": "Petts", "follower_count": 5100,
                                         "following_count": 80, "likes_count": 90000, "video_count": 2}}, "error": {"code": "ok"}}),
    ])
    r = tiktok.collect({}, {"access_token": "A", "refresh_token": "R"}, s)
    t = r["metrics"][iso(today())]
    assert t["views_total"] == 1500 and t["likes_total"] == 140 and t["followers"] == 5100
    assert r["credentials"]["refresh_token"] == "R2"
    assert [p["title"] for p in r["posts"]] == ["SoLA", "detrás de cámaras"]


# ------------------------------------------------------------------ YouTube
def test_youtube_collect():
    s = FakeSession([
        ("oauth2.googleapis.com/token", {"access_token": "Y", "expires_in": 3600}),
        ("/channels", {"items": [{"id": "UC1", "snippet": {"title": "DE LA V Records"},
                                  "statistics": {"subscriberCount": "420", "viewCount": "90000", "videoCount": "12"},
                                  "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}}}]}),
        ("youtubeanalytics", {"columnHeaders": [{"name": "day"}, {"name": "views"}, {"name": "estimatedMinutesWatched"},
                                                {"name": "likes"}, {"name": "comments"}, {"name": "shares"},
                                                {"name": "subscribersGained"}, {"name": "subscribersLost"}],
                              "rows": [["2026-12-05", 300, 520, 20, 3, 2, 4, 1]]}),
        ("/playlistItems", {"items": [{"contentDetails": {"videoId": "vid1"}}, {"contentDetails": {"videoId": "vid2"}}]}),
        ("/videos", {"items": [
            {"id": "vid1", "snippet": {"title": "MIGAJAS (Visualizer)", "publishedAt": "2026-11-20T18:00:00Z"},
             "statistics": {"viewCount": "4000", "likeCount": "300", "commentCount": "25"}, "contentDetails": {"duration": "PT3M41S"}},
            {"id": "vid2", "snippet": {"title": "Snippet"}, "statistics": {"viewCount": "900"}, "contentDetails": {"duration": "PT45S"}}]}),
    ])
    r = youtube.collect({}, {"refresh_token": "RT"}, s)
    d = r["metrics"]["2026-12-05"]
    assert d["views"] == 300 and d["watch_minutes"] == 520 and d["interactions"] == 25 and d["followers_gained"] == 4
    assert r["metrics"][iso(today())]["followers"] == 420
    assert [p["type"] for p in r["posts"]] == ["VIDEO", "SHORT"]


# ------------------------------------------------------------------ derivados (TikTok)
class FakeDB:
    def __init__(self, prev):
        self.prev = prev

    def latest_metric_before(self, account_id, metric, before):
        return self.prev.get(metric)


def test_derive_daily_from_totals():
    d0 = today()
    metrics = {iso(d0): {"views_total": 1500.0, "likes_total": 140.0, "comments_total": 7.0, "shares_total": 8.0}}
    prev_day = iso(d0 - timedelta(days=1))
    two_ago = iso(d0 - timedelta(days=2))
    db = FakeDB({"views_total": {"date": prev_day, "value": 1300}, "likes_total": {"date": two_ago, "value": 100},
                 "comments_total": {"date": prev_day, "value": 7}, "shares_total": None})
    run.derive_daily(db, 1, metrics, [("views_total", "views"), ("likes_total", "likes"),
                                      ("comments_total", "comments"), ("shares_total", "shares")])
    # views: 200 nuevas desde la lectura de ayer -> se apuntan a ayer
    assert metrics[iso(d0 - timedelta(days=1))]["views"] == 200
    # likes: hueco de 2 días -> 40 repartidos en 20 + 20
    assert metrics[iso(d0 - timedelta(days=1))]["likes"] == 20
    assert metrics[iso(d0 - timedelta(days=2))]["likes"] == 20
    assert metrics[iso(d0 - timedelta(days=1))]["interactions"] == 20  # 20 likes + 0 comentarios


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("✔", name)
