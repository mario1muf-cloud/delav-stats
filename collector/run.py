"""Ejecución diaria: recoge las métricas de todas las cuentas conectadas.

Uso:  python run.py            (todas las cuentas)
      python run.py --solo instagram
Variables de entorno: ver README (SUPABASE_URL, SUPABASE_SERVICE_KEY, claves de cada API).
"""
from __future__ import annotations

import argparse
import sys
import traceback
from datetime import date, datetime, timedelta, timezone

import requests

import common  # noqa: F401  (carga .env)
import instagram
import tiktok
import youtube
from common import TokenExpired, iso, today
from db import DB

COLLECTORS = {"instagram": instagram, "tiktok": tiktok, "youtube": youtube}


def derive_daily(db: DB, account_id: int, metrics: dict, pairs: list[tuple[str, str]]) -> None:
    """Convierte totales acumulados en valores del día (hoy - último registro anterior)."""
    d0 = iso(today())
    todays = metrics.get(d0, {})
    for total_key, daily_key in pairs:
        if todays.get(total_key) is None:
            continue
        prev = db.latest_metric_before(account_id, total_key, d0)
        if not prev:
            continue
        gap = (date.fromisoformat(d0) - date.fromisoformat(prev["date"])).days
        delta = max(0.0, todays[total_key] - float(prev["value"]))
        # El crecimiento entre la última lectura y hoy se apunta en el día de ayer
        # (que es cuando ocurrió casi todo); si hubo días sin datos, se reparte.
        for i in range(1, gap + 1):
            day = iso(date.fromisoformat(d0) - timedelta(days=i))
            metrics.setdefault(day, {})[daily_key] = round(delta / gap, 2)
    for day, vals in metrics.items():
        if day != d0 and "interactions" not in vals and any(k in vals for k in ("likes", "comments", "shares")):
            vals["interactions"] = sum(vals.get(k) or 0 for k in ("likes", "comments", "shares", "saves"))


def run_account(db: DB, acc: dict, session: requests.Session) -> str:
    cred = acc.get("credentials") or {}
    if isinstance(cred, list):
        cred = cred[0] if cred else {}
    if not cred.get("access_token") and not cred.get("refresh_token"):
        return "sin conectar"
    now = datetime.now(timezone.utc).isoformat()
    mod = COLLECTORS[acc["platform"]]
    try:
        res = mod.collect(acc, cred, session)
    except Exception as e:  # noqa: BLE001  se guarda el error y se sigue con las demás cuentas
        msg = str(e) if isinstance(e, TokenExpired) else f"{type(e).__name__}: {e}"
        db.save_credentials(acc["id"], last_run_at=now, last_error=msg[:500])
        raise
    if res.get("credentials"):
        db.save_credentials(acc["id"], **res["credentials"])
    derive_daily(db, acc["id"], res["metrics"], res.get("derive_daily_from_totals", []))
    n_metrics = db.save_metrics(acc["id"], res["metrics"])
    n_posts = db.save_posts(acc["id"], iso(today()), res.get("posts", []))
    profile = {k: v for k, v in (res.get("profile") or {}).items() if v}
    if profile:
        db.update("accounts", {"id": acc["id"]}, profile)
    note = "; ".join(res.get("notes") or [])
    db.save_credentials(acc["id"], last_run_at=now, last_ok_at=now, last_error=note or None)
    return f"{n_metrics} métricas, {n_posts} publicaciones" + (f" ({note})" if note else "")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--solo", choices=list(COLLECTORS), help="recoger solo una plataforma")
    args = ap.parse_args()

    db = DB()
    run = db.insert("collector_runs", {"ok": None})[0]
    session = requests.Session()
    lines, failures = [], 0
    for acc in db.accounts_with_credentials():
        if args.solo and acc["platform"] != args.solo:
            continue
        label = f"{acc['platform']}/@{acc['handle']}"
        try:
            lines.append(f"✔ {label}: {run_account(db, acc, session)}")
        except Exception as e:  # noqa: BLE001
            failures += 1
            lines.append(f"✘ {label}: {e}")
            traceback.print_exc()
    summary = "\n".join(lines) or "No hay cuentas conectadas todavía."
    print(summary)
    db.update("collector_runs", {"id": run["id"]},
              {"finished_at": datetime.now(timezone.utc).isoformat(), "ok": failures == 0, "summary": summary})
    return 1 if failures and failures == len(lines) else 0


if __name__ == "__main__":
    sys.exit(main())
