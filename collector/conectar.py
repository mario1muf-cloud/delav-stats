"""Conecta las cuentas de DELAV e importa el histórico. Se ejecuta en tu ordenador.

Ejemplos:
  python conectar.py instagram --token IGAA...
  python conectar.py tiktok
  python conectar.py youtube
  python conectar.py importar historico_metricool.csv     (histórico: fecha,red,cuenta,metrica,valor)
  python conectar.py estado

Lee las claves de un archivo .env en esta carpeta (copia .env.example).
"""
from __future__ import annotations

import argparse
import http.server
import os
import secrets
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

import requests


from common import request_json, utc_in
from db import DB


def need(*names: str) -> None:
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        sys.exit(f"Faltan en el .env: {', '.join(missing)}")


# ---------------------------------------------------------------- Instagram
def connect_instagram(db: DB, a) -> None:
    token = a.token or input("Pega el token de Instagram (Meta → tu app → Instagram → Generar token): ").strip()
    s = requests.Session()
    me = request_json(s, "GET", "https://graph.instagram.com/me",
                      params={"fields": "user_id,username,name,account_type", "access_token": token})
    handle = a.handle or me.get("username")
    if a.handle and me.get("username") and me["username"].lower() != a.handle.lower():
        print(f"Ojo: el token es de @{me['username']}, no de @{a.handle}. Uso @{me['username']}.")
        handle = me["username"]
    acc = db.ensure_account("instagram", handle, external_id=str(me.get("user_id") or ""),
                            display_name=me.get("name") or handle)
    expires = utc_in(60 * 86400)
    # Si es un token corto, lo cambiamos por uno de 60 días (necesita el secreto de la app).
    if os.environ.get("IG_APP_SECRET"):
        try:
            long = request_json(s, "GET", "https://graph.instagram.com/access_token", params={
                "grant_type": "ig_exchange_token", "client_secret": os.environ["IG_APP_SECRET"], "access_token": token})
            token, expires = long["access_token"], utc_in(long.get("expires_in", 5184000))
        except Exception:  # noqa: BLE001  ya era un token largo
            pass
    db.save_credentials(acc["id"], access_token=token, expires_at=expires, last_error=None)
    print(f"✔ Instagram @{handle} conectado ({me.get('account_type', 'cuenta profesional')}).")


# ---------------------------------------------------------------- TikTok
def connect_tiktok(db: DB, a) -> None:
    need("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REDIRECT_URI")
    state = secrets.token_urlsafe(12)
    url = "https://www.tiktok.com/v2/auth/authorize/?" + urllib.parse.urlencode({
        "client_key": os.environ["TIKTOK_CLIENT_KEY"],
        "scope": "user.info.basic,user.info.profile,user.info.stats,video.list",
        "response_type": "code",
        "redirect_uri": os.environ["TIKTOK_REDIRECT_URI"],
        "state": state,
    })
    print("\n1) Abre este enlace con la sesión de TikTok de la cuenta que quieres conectar:\n\n" + url)
    print("\n2) Acepta los permisos. Te llevará a la página 'Conectar' del panel, que te enseña un código.")
    webbrowser.open(url)
    code = input("\n3) Pega aquí el código: ").strip()
    code = urllib.parse.unquote(code)
    s = requests.Session()
    tok = request_json(s, "POST", "https://open.tiktokapis.com/v2/oauth/token/", data={
        "client_key": os.environ["TIKTOK_CLIENT_KEY"],
        "client_secret": os.environ["TIKTOK_CLIENT_SECRET"],
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": os.environ["TIKTOK_REDIRECT_URI"],
    }, headers={"Content-Type": "application/x-www-form-urlencoded"})
    if "access_token" not in tok:
        sys.exit(f"TikTok no dio el token: {tok}")
    scopes = tok.get("scope", "")
    if "user.info.stats" not in scopes or "video.list" not in scopes:
        print(f"Ojo: solo se aceptaron estos permisos: {scopes}. Faltarán datos.")
    user = request_json(s, "GET", "https://open.tiktokapis.com/v2/user/info/",
                        params={"fields": "open_id,display_name,username"},
                        headers={"Authorization": f"Bearer {tok['access_token']}"}).get("data", {}).get("user", {})
    handle = user.get("username") or a.handle
    acc = db.ensure_account("tiktok", handle, external_id=user.get("open_id"),
                            display_name=user.get("display_name"))
    db.save_credentials(acc["id"], access_token=tok["access_token"], refresh_token=tok["refresh_token"],
                        expires_at=utc_in(tok.get("expires_in", 86400)),
                        refresh_expires_at=utc_in(tok.get("refresh_expires_in", 31536000)), last_error=None)
    print(f"✔ TikTok @{handle} conectado.")


# ---------------------------------------------------------------- YouTube
def connect_youtube(db: DB, a) -> None:
    need("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")
    port = 8765
    redirect = f"http://127.0.0.1:{port}/"
    got: dict = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2>Listo. Ya puedes cerrar esta pestaña y volver a la terminal.</h2>".encode())

        def log_message(self, *args):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", port), H)
    t = threading.Thread(target=srv.handle_request, daemon=True)
    t.start()
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": "https://www.googleapis.com/auth/youtube.readonly https://www.googleapis.com/auth/yt-analytics.readonly",
        "access_type": "offline",
        "prompt": "consent",
    })
    print("Se abrirá el navegador. Entra con la cuenta de Google dueña del canal y acepta.\n" + url)
    webbrowser.open(url)
    t.join(timeout=300)
    srv.server_close()
    if "code" not in got:
        sys.exit(f"No llegó el código de Google ({got.get('error', 'tiempo agotado')}).")
    s = requests.Session()
    tok = request_json(s, "POST", "https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
        "code": got["code"], "grant_type": "authorization_code", "redirect_uri": redirect,
    })
    ch = request_json(s, "GET", "https://www.googleapis.com/youtube/v3/channels",
                      params={"part": "snippet", "mine": "true"},
                      headers={"Authorization": f"Bearer {tok['access_token']}"}).get("items", [])
    if not ch:
        sys.exit("Esa cuenta de Google no tiene canal de YouTube.")
    title = ch[0]["snippet"]["title"]
    handle = a.handle or ch[0]["snippet"].get("customUrl", title).lstrip("@")
    acc = db.ensure_account("youtube", handle, external_id=ch[0]["id"], display_name=title)
    db.save_credentials(acc["id"], access_token=tok["access_token"], refresh_token=tok.get("refresh_token"),
                        expires_at=utc_in(tok.get("expires_in", 3600)), last_error=None)
    print(f"✔ YouTube «{title}» conectado.")


# ---------------------------------------------------------------- histórico CSV
METRICAS = {"followers", "following", "posts_total", "views", "reach", "interactions", "likes", "comments",
            "shares", "saves", "profile_views", "accounts_engaged", "watch_minutes", "followers_gained",
            "followers_lost", "views_total", "likes_total", "comments_total", "shares_total"}


def import_csv(db: DB, a) -> None:
    """Importa un CSV con columnas fecha,red,cuenta,metrica,valor (separado por , o ;)."""
    import csv
    import re
    text = Path(a.archivo).read_text(encoding="utf-8-sig")
    sep = ";" if text.splitlines()[0].count(";") > text.splitlines()[0].count(",") else ","
    rows = list(csv.DictReader(text.splitlines(), delimiter=sep))
    norm = lambda k: k.strip().lower().replace("é", "e").replace("í", "i")  # noqa: E731
    accounts = {(x["platform"], x["handle"].lower()): x["id"] for x in db.select("accounts", select="id,platform,handle")}
    ok, errores = [], []
    for i, r in enumerate(rows, start=2):
        r = {norm(k): (v or "").strip() for k, v in r.items() if k}
        fecha = r.get("fecha", "")
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", fecha)
        if m:
            fecha = f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
        red, cuenta, metrica = r.get("red", "").lower(), r.get("cuenta", "").lstrip("@").lower(), r.get("metrica", "").lower()
        valor = r.get("valor", "").replace(" ", "")
        if "," in valor:                                   # 1.520,5 o 3400,5
            valor = valor.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", valor):     # 1.520 = mil quinientos veinte
            valor = valor.replace(".", "")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
            errores.append(f"línea {i}: fecha no válida ({r.get('fecha')})"); continue
        if (red, cuenta) not in accounts:
            errores.append(f"línea {i}: no existe {red} @{cuenta} (conéctala antes)"); continue
        if metrica not in METRICAS:
            errores.append(f"línea {i}: métrica desconocida «{metrica}»"); continue
        try:
            ok.append({"account_id": accounts[(red, cuenta)], "date": fecha, "metric": metrica,
                       "value": float(valor), "source": "csv"})
        except ValueError:
            errores.append(f"línea {i}: valor no numérico ({r.get('valor')})")
    for j in range(0, len(ok), 500):
        db.upsert("metrics", ok[j:j + 500], on_conflict="account_id,date,metric")
    print(f"✔ Importadas {len(ok)} filas.")
    for e in errores[:20]:
        print("  ✘", e)
    if len(errores) > 20:
        print(f"  … y {len(errores) - 20} errores más")


def status(db: DB, a) -> None:
    for acc in db.select("accounts", select="platform,handle,credentials(last_ok_at,last_error,expires_at)",
                         order="platform,handle"):
        c = acc.get("credentials") or {}
        c = c[0] if isinstance(c, list) and c else c if isinstance(c, dict) else {}
        print(f"{acc['platform']:<10} @{acc['handle']:<24} "
              f"último OK: {c.get('last_ok_at') or '—'}  {('⚠ ' + c['last_error']) if c.get('last_error') else ''}")


def main() -> None:
    need("SUPABASE_URL", "SUPABASE_SERVICE_KEY")
    ap = argparse.ArgumentParser(description="Conectar cuentas a DELAV STATS")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("instagram", "tiktok", "youtube"):
        p = sub.add_parser(name)
        p.add_argument("--handle", help="usuario o nombre de la cuenta (si no, se usa el de la plataforma)")
        if name == "instagram":
            p.add_argument("--token")
    p = sub.add_parser("importar", help="importar histórico desde CSV")
    p.add_argument("archivo")
    sub.add_parser("estado")
    a = ap.parse_args()
    db = DB()
    {"instagram": connect_instagram, "tiktok": connect_tiktok, "youtube": connect_youtube,
     "importar": import_csv, "estado": status}[a.cmd](db, a)


if __name__ == "__main__":
    main()
