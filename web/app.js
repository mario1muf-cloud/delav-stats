/* DELAV STATS · panel
 * Lee de Supabase (o genera datos de ejemplo con ?demo) y pinta KPIs, gráficas y tablas.
 */
(() => {
  "use strict";

  // ------------------------------------------------------------------ catálogo
  const PLATFORMS = {
    instagram: { name: "Instagram", color: "#E1306C", short: "IG" },
    tiktok:    { name: "TikTok",    color: "#F2F2F2", short: "TT" },
    youtube:   { name: "YouTube",   color: "#FF3B30", short: "YT" },
  };
  const METRICS = {
    followers: "Seguidores", following: "Seguidos", posts_total: "Publicaciones (total)",
    views: "Visualizaciones", reach: "Alcance", interactions: "Interacciones",
    likes: "Me gusta", comments: "Comentarios", shares: "Compartidos", saves: "Guardados",
    profile_views: "Visitas al perfil", accounts_engaged: "Cuentas que interactuaron",
    watch_minutes: "Minutos vistos", followers_gained: "Seguidores ganados", followers_lost: "Seguidores perdidos",
    views_total: "Visualizaciones (acumulado)", likes_total: "Me gusta (acumulado)",
    comments_total: "Comentarios (acumulado)", shares_total: "Compartidos (acumulado)",
    likes_received_total: "Me gusta recibidos (perfil)",
  };
  const SERIES_COLORS = ["#72d0b0", "#E1306C", "#F4A261", "#8E7DFF", "#F2F2F2", "#5BC0EB", "#9BC53D", "#FF5C5C", "#FFD166", "#C77DFF", "#06D6A0", "#EF476F"];

  const cfg = window.DELAV_CONFIG || {};
  const params = new URLSearchParams(location.search);
  const DEMO = params.has("demo") || !cfg.supabaseUrl || cfg.supabaseUrl.includes("xxxx");
  if (cfg.brandColor) document.documentElement.style.setProperty("--brand", cfg.brandColor);

  const $ = (s) => document.querySelector(s);
  const nf = new Intl.NumberFormat("es-ES");
  const nfc = new Intl.NumberFormat("es-ES", { notation: "compact", maximumFractionDigits: 1 });
  const fmt = (v) => (v == null || isNaN(v) ? "—" : Math.abs(v) >= 10000 ? nfc.format(v) : nf.format(Math.round(v)));
  const pct = (v) => (v == null || !isFinite(v) ? "—" : (v * 100).toFixed(1).replace(".", ",") + " %");
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const addDays = (s, n) => { const d = new Date(s + "T12:00:00"); d.setDate(d.getDate() + n); return ymd(d); };
  const dayRange = (a, b) => { const out = []; for (let d = a; d <= b; d = addDays(d, 1)) out.push(d); return out; };
  const shortDate = (s) => new Date(s + "T12:00:00").toLocaleDateString("es-ES", { day: "numeric", month: "short" });

  // ------------------------------------------------------------------ estado
  const state = {
    period: 30, platform: "", followersMode: "abs", activityMetric: "views", postsSort: "views",
    accounts: [], M: {}, posts: [], status: {}, lastRun: null,
  };
  let sb = null;
  const charts = {};

  // ------------------------------------------------------------------ arranque
  async function boot() {
    if (DEMO) banner("Modo demostración: datos de ejemplo inventados. Configura <code>config.js</code> para ver los reales.", false);
    else sb = window.supabase.createClient(cfg.supabaseUrl, cfg.supabaseAnonKey, { auth: { persistSession: false } });
    bindUI();
    await load();
  }
  function banner(html, warn) { const b = $("#banner"); b.innerHTML = html; b.classList.remove("hidden"); b.classList.toggle("warn", !!warn); }

  // ------------------------------------------------------------------ datos
  const bounds = () => {
    const end = ymd(new Date());
    const start = addDays(end, -(state.period - 1));
    return { end, start, prevStart: addDays(start, -state.period), prevEnd: addDays(start, -1) };
  };

  async function fetchAll(build) {
    const out = []; const size = 1000;
    for (let from = 0; ; from += size) {
      const { data, error } = await build().range(from, from + size - 1);
      if (error) throw error;
      out.push(...data);
      if (data.length < size) return out;
    }
  }

  async function load() {
    const b = bounds();
    // pedimos un día extra antes del periodo anterior para poder calcular deltas
    const from = addDays(b.prevStart, -1);
    if (DEMO) {
      const d = demoData();
      state.accounts = d.accounts; state.status = d.status; state.lastRun = d.lastRun;
      indexMetrics(d.metrics.filter((r) => r.date >= from));
      state.posts = d.posts.filter((p) => p.published_at.slice(0, 10) >= b.start);
      return render();
    }
    try {
      const [accounts, metrics, posts, status, runs] = await Promise.all([
        sb.from("accounts").select("*").eq("active", true).order("platform").then((r) => { if (r.error) throw r.error; return r.data; }),
        fetchAll(() => sb.from("metrics").select("account_id,date,metric,value,source").gte("date", from).order("date")),
        fetchAll(() => sb.from("posts").select("*,post_metrics(date,views,reach,likes,comments,shares,saves)").gte("published_at", b.start)),
        sb.rpc("connection_status").then((r) => r.data || []),
        sb.from("collector_runs").select("*").order("started_at", { ascending: false }).limit(1).then((r) => r.data || []),
      ]);
      state.accounts = accounts;
      indexMetrics(metrics);
      state.posts = posts.map((p) => {
        const last = (p.post_metrics || []).sort((a, z) => (a.date < z.date ? 1 : -1))[0] || {};
        return { ...p, ...last };
      });
      state.status = Object.fromEntries(status.map((s) => [s.account_id, s]));
      state.lastRun = runs[0] || null;
      render();
    } catch (e) {
      banner("Error cargando datos: " + esc(e.message || e), true);
    }
  }

  function indexMetrics(rows) {
    const M = {};
    for (const r of rows) {
      const a = (M[r.account_id] ||= {});
      const m = (a[r.metric] ||= { byDate: {}, dates: [] });
      if (!(r.date in m.byDate)) m.dates.push(r.date);
      m.byDate[r.date] = Number(r.value);
    }
    for (const a of Object.values(M)) for (const m of Object.values(a)) m.dates.sort();
    state.M = M;
  }

  const series = (acc, metric) => state.M[acc]?.[metric];
  function latestOnOrBefore(acc, metric, date) {
    const s = series(acc, metric); if (!s) return null;
    for (let i = s.dates.length - 1; i >= 0; i--) if (s.dates[i] <= date) return { date: s.dates[i], value: s.byDate[s.dates[i]] };
    return null;
  }
  function sumRange(acc, metric, a, b) {
    const s = series(acc, metric); if (!s) return null;
    let t = 0, any = false;
    for (const d of s.dates) if (d >= a && d <= b) { t += s.byDate[d]; any = true; }
    return any ? t : null;
  }
  const add = (a, b) => (a == null ? b : b == null ? a : a + b);

  const selected = () => state.accounts.filter((a) => !state.platform || a.platform === state.platform);

  // ------------------------------------------------------------------ pintar
  function render() {
    const accs = selected();
    const b = bounds();
    renderKPIs(accs, b);
    renderFollowers(accs, b);
    renderActivity(accs, b);
    renderAccounts(accs, b);
    renderPosts(accs);
    const lr = state.lastRun;
    $("#footer").innerHTML = lr
      ? `Última recogida automática: ${new Date(lr.started_at).toLocaleString("es-ES")} · ${lr.ok ? "correcta" : lr.ok === false ? "con errores" : "en curso"}`
      : "Aún no se ha ejecutado el recolector automático.";
  }

  function deltaHTML(cur, prev, asPct = true) {
    if (cur == null || prev == null) return `<span class="delta flat">sin comparación</span>`;
    const diff = cur - prev;
    const cls = diff > 0 ? "up" : diff < 0 ? "down" : "flat";
    const arrow = diff > 0 ? "▲" : diff < 0 ? "▼" : "■";
    const rel = asPct && prev ? ` (${(diff / prev * 100).toFixed(1).replace(".", ",")} %)` : "";
    return `<span class="delta ${cls}">${arrow} ${diff > 0 ? "+" : ""}${fmt(diff)}${rel}</span>`;
  }

  function renderKPIs(accs, b) {
    let fNow = null, fStartAll = null, fNowWithStart = null;
    let views = null, viewsPrev = null, inter = null, interPrev = null, reach = null, reachPrev = null;
    let erV = 0, erI = 0, erVp = 0, erIp = 0; // engagement solo con cuentas que tienen ambos datos
    for (const a of accs) {
      const now = latestOnOrBefore(a.id, "followers", b.end)?.value;
      const st = latestOnOrBefore(a.id, "followers", b.prevEnd)?.value;
      fNow = add(fNow, now);
      if (now != null && st != null) { fNowWithStart = add(fNowWithStart, now); fStartAll = add(fStartAll, st); }
      views = add(views, sumRange(a.id, "views", b.start, b.end));
      viewsPrev = add(viewsPrev, sumRange(a.id, "views", b.prevStart, b.prevEnd));
      inter = add(inter, sumRange(a.id, "interactions", b.start, b.end));
      interPrev = add(interPrev, sumRange(a.id, "interactions", b.prevStart, b.prevEnd));
      reach = add(reach, sumRange(a.id, "reach", b.start, b.end));
      reachPrev = add(reachPrev, sumRange(a.id, "reach", b.prevStart, b.prevEnd));
      const v1 = sumRange(a.id, "views", b.start, b.end), i1 = sumRange(a.id, "interactions", b.start, b.end);
      if (v1 && i1 != null) { erV += v1; erI += i1; }
      const v0 = sumRange(a.id, "views", b.prevStart, b.prevEnd), i0 = sumRange(a.id, "interactions", b.prevStart, b.prevEnd);
      if (v0 && i0 != null) { erVp += v0; erIp += i0; }
    }
    const er = erV ? erI / erV : null, erPrev = erVp ? erIp / erVp : null;
    const per = state.period === 365 ? "el último año" : `los últimos ${state.period} días`;
    const kpis = [
      ["Seguidores", fmt(fNow), deltaHTML(fNowWithStart, fStartAll), `crecimiento en ${per}`],
      ["Visualizaciones", fmt(views), deltaHTML(views, viewsPrev), "vs. periodo anterior"],
      ["Interacciones", fmt(inter), deltaHTML(inter, interPrev), "me gusta, comentarios, compartidos y guardados"],
      ["Engagement", pct(er), er != null && erPrev != null
        ? `<span class="delta ${er >= erPrev ? "up" : "down"}">${er >= erPrev ? "▲" : "▼"} ${((er - erPrev) * 100).toFixed(2).replace(".", ",")} pts</span>` : `<span class="delta flat">sin comparación</span>`,
        "interacciones / visualizaciones"],
    ];
    if (reach != null) kpis.push(["Alcance Instagram", fmt(reach), deltaHTML(reach, reachPrev), "cuentas únicas alcanzadas (suma diaria)"]);
    $("#kpis").innerHTML = kpis.map(([l, v, d, s]) =>
      `<div class="kpi"><div class="label">${l}</div><div class="value">${v}</div>${d}<div class="sub">${s}</div></div>`).join("");
  }

  function baseChartOpts(stacked) {
    Chart.defaults.color = "#8c8c92";
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    return {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { position: "bottom", labels: { boxWidth: 10, boxHeight: 10, usePointStyle: true } },
        tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${c.parsed.y == null ? "—" : nf.format(Math.round(c.parsed.y))}` } },
      },
      scales: {
        x: { stacked, grid: { display: false }, ticks: { maxTicksLimit: 8, autoSkip: true } },
        y: { stacked, grid: { color: "#1f1f23" }, ticks: { callback: (v) => fmt(v) } },
      },
    };
  }
  function draw(id, type, labels, datasets, opts) {
    charts[id]?.destroy();
    charts[id] = new Chart(document.getElementById(id), { type, data: { labels, datasets }, options: opts });
  }

  function renderFollowers(accs, b) {
    const days = dayRange(b.start, b.end);
    const ds = [];
    accs.forEach((a, i) => {
      const s = series(a.id, "followers"); if (!s) return;
      let base = null;
      const data = days.map((d) => {
        const v = s.byDate[d];
        if (v == null) return null;
        if (base == null) base = latestOnOrBefore(a.id, "followers", addDays(b.start, -1))?.value ?? v;
        return state.followersMode === "growth" ? v - base : v;
      });
      if (data.every((v) => v == null)) return;
      const samePlatform = accs.filter((x) => x.platform === a.platform).length > 1;
      const c = samePlatform ? SERIES_COLORS[i % SERIES_COLORS.length] : PLATFORMS[a.platform].color;
      ds.push({ label: `${PLATFORMS[a.platform].short} @${a.handle}`, data, borderColor: c, backgroundColor: c,
        pointRadius: 0, borderWidth: 2, tension: .25, spanGaps: true });
    });
    draw("ch-followers", "line", days.map(shortDate), ds, baseChartOpts(false));
  }

  function renderActivity(accs, b) {
    const days = dayRange(b.start, b.end);
    const m = state.activityMetric;
    const ds = [];
    for (const [p, info] of Object.entries(PLATFORMS)) {
      const pa = accs.filter((a) => a.platform === p);
      if (!pa.length) continue;
      const data = days.map((d) => pa.reduce((t, a) => add(t, series(a.id, m)?.byDate[d] ?? null), null));
      if (data.every((v) => v == null)) continue;
      ds.push({ label: info.name, data, backgroundColor: info.color, borderRadius: 3, maxBarThickness: 18 });
    }
    draw("ch-activity", "bar", days.map(shortDate), ds, baseChartOpts(true));
  }

  function statusCell(a) {
    const s = state.status[a.id];
    if (!s) return `<span class="status-warn">sin conectar</span>`;
    if (s.last_error && (!s.last_ok_at || s.last_run_at > s.last_ok_at)) return `<span class="status-err" title="${esc(s.last_error)}">⚠ error</span>`;
    const soon = (iso, days) => iso && (new Date(iso) - Date.now()) / 864e5 < days;
    if (a.platform === "instagram" && soon(s.expires_at, 10)) return `<span class="status-warn" title="Se renueva solo; si falla, vuelve a conectar">token caduca pronto</span>`;
    if (a.platform === "tiktok" && soon(s.refresh_expires_at, 30)) return `<span class="status-warn">reconectar pronto</span>`;
    if (!s.last_ok_at) return `<span class="status-warn">pendiente</span>`;
    const h = (Date.now() - new Date(s.last_ok_at)) / 36e5;
    return h < 36 ? `<span class="status-ok">● al día</span>` : `<span class="status-warn" title="Último dato: ${new Date(s.last_ok_at).toLocaleString("es-ES")}">hace ${Math.round(h / 24)} d</span>`;
  }

  function renderAccounts(accs, b) {
    $("#accounts-count").textContent = `${accs.length} cuentas`;
    const rows = accs.map((a) => {
      const now = latestOnOrBefore(a.id, "followers", b.end)?.value;
      const st = latestOnOrBefore(a.id, "followers", b.prevEnd)?.value;
      const v = sumRange(a.id, "views", b.start, b.end);
      const it = sumRange(a.id, "interactions", b.start, b.end);
      const p = PLATFORMS[a.platform];
      const viewsCell = fmt(v);
      return { a, now, html: `<tr>
        <td><div class="acc">${a.avatar_url ? `<img class="avatar" src="${esc(a.avatar_url)}" alt="" referrerpolicy="no-referrer">` : `<span class="avatar">${p.short}</span>`}
          <div><strong>@${esc(a.handle)}</strong><br><span style="color:var(--muted);font-size:12px">${esc(a.display_name || "")}</span></div></div></td>
        <td><span class="dot" style="background:${p.color}"></span>${p.name}</td>
        <td class="n">${fmt(now)}</td>
        <td class="n">${now != null && st != null ? deltaHTML(now, st) : "—"}</td>
        <td class="n">${viewsCell}</td>
        <td class="n">${fmt(it)}</td>
        <td class="n">${v && it != null ? pct(it / v) : "—"}</td>
        <td class="n">${fmt(latestOnOrBefore(a.id, "posts_total", b.end)?.value)}</td>
        <td>${statusCell(a)}</td></tr>` };
    }).sort((x, y) => (y.now ?? -1) - (x.now ?? -1));
    $("#t-accounts").innerHTML = `<thead><tr><th>Cuenta</th><th>Red</th><th class="n">Seguidores</th><th class="n">Δ periodo</th>
      <th class="n">Visualizaciones</th><th class="n">Interacciones</th><th class="n">Engagement</th><th class="n">Publicaciones</th><th>Estado</th></tr></thead>
      <tbody>${rows.map((r) => r.html).join("") || `<tr><td colspan="9" style="color:var(--muted)">No hay cuentas con estos filtros.</td></tr>`}</tbody>`;
  }

  function renderPosts(accs) {
    const ids = new Set(accs.map((a) => a.id));
    const byId = Object.fromEntries(state.accounts.map((a) => [a.id, a]));
    const list = state.posts.filter((p) => ids.has(p.account_id)).map((p) => {
      const interactions = ["likes", "comments", "shares", "saves"].reduce((t, k) => t + (Number(p[k]) || 0), 0);
      return { ...p, interactions, engagement: p.views ? interactions / p.views : null };
    });
    const k = state.postsSort;
    list.sort((a, z) => (z[k] ?? -1) - (a[k] ?? -1));
    const rows = list.slice(0, 15).map((p) => {
      const a = byId[p.account_id]; const pl = PLATFORMS[a.platform];
      return `<tr>
        <td><div class="acc">${p.thumbnail_url ? `<img class="thumb" src="${esc(p.thumbnail_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span class="thumb"></span>`}
          <a class="post-title" href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.title || "(sin título)")}</a></div></td>
        <td><span class="dot" style="background:${pl.color}"></span>${pl.name}</td>
        <td>${p.published_at ? new Date(p.published_at).toLocaleDateString("es-ES", { day: "numeric", month: "short" }) : "—"}</td>
        <td><span class="pill">${esc(p.type || "")}</span></td>
        <td class="n">${fmt(p.views)}</td><td class="n">${fmt(p.likes)}</td><td class="n">${fmt(p.comments)}</td>
        <td class="n">${fmt(p.shares)}</td><td class="n">${fmt(p.saves)}</td><td class="n">${pct(p.engagement)}</td></tr>`;
    });
    $("#t-posts").innerHTML = `<thead><tr><th>Publicación</th><th>Red</th><th>Fecha</th><th>Tipo</th><th class="n">Vistas</th><th class="n">Me gusta</th>
      <th class="n">Coment.</th><th class="n">Compart.</th><th class="n">Guard.</th><th class="n">Engagement</th></tr></thead>
      <tbody>${rows.join("") || `<tr><td colspan="10" style="color:var(--muted)">No hay publicaciones en este periodo.</td></tr>`}</tbody>`;
  }

  function download(name, text) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["﻿" + text], { type: "text/csv;charset=utf-8" }));
    a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  // ------------------------------------------------------------------ eventos
  let bound = false;
  function bindUI() {
    if (bound) return; bound = true;
    const seg = (sel, key, reload) => $(sel).addEventListener("click", (e) => {
      const btn = e.target.closest("button"); if (!btn) return;
      $(sel).querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === btn));
      state[key] = key === "period" ? Number(btn.dataset.v) : btn.dataset.v;
      reload ? load() : render();
    });
    seg("#f-period", "period", true);
    seg("#followers-mode", "followersMode");
    seg("#activity-metric", "activityMetric");
    seg("#posts-sort", "postsSort");
    seg("#f-platform", "platform");

    $("#btn-export").addEventListener("click", () => {
      const b = bounds(); const accs = selected(); const out = ["fecha,red,cuenta,metrica,valor"];
      for (const a of accs) for (const [m, s] of Object.entries(state.M[a.id] || {}))
        for (const d of s.dates) if (d >= b.start && d <= b.end) out.push([d, a.platform, a.handle, m, s.byDate[d]].join(","));
      download(`delav_stats_${b.start}_${b.end}.csv`, out.join("\n"));
    });
  }

  // ------------------------------------------------------------------ demo
  function demoData() {
    let seed = 7; const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    const accounts = [
      [1, "instagram", "delav.records", "DE LA V Records", 1850, 9, 1400],
      [2, "tiktok", "delav.records", "DE LA V Records", 900, 12, 3800],
      [3, "youtube", "delavrecords", "DE LA V Records", 420, 2, 650],
    ];
    const end = ymd(new Date()); const start = addDays(end, -800);
    const metrics = []; const posts = [];
    for (const [id, platform, , , f0, growth, v0] of accounts) {
      let f = f0;
      dayRange(start, end).forEach((d, i) => {
        const boost = (i % 97 > 90) ? 4 : 1; // picos de lanzamiento
        f += Math.round((growth / 5) * (0.4 + rnd()) * boost - rnd());
        const views = Math.round(v0 * (0.5 + rnd()) * boost * (1 + i / 900));
        const inter = Math.round(views * (0.04 + rnd() * 0.05));
        metrics.push({ account_id: id, date: d, metric: "followers", value: f },
          { account_id: id, date: d, metric: "views", value: views },
          { account_id: id, date: d, metric: "interactions", value: inter },
          { account_id: id, date: d, metric: "posts_total", value: 40 + Math.floor(i / 4) });
        if (platform === "instagram") metrics.push({ account_id: id, date: d, metric: "reach", value: Math.round(views * 0.55) });
        if (i % 3 === 0 && i > 700) {
          const pv = Math.round(v0 * (2 + rnd() * 10));
          posts.push({ id: id * 1000 + i, account_id: id, published_at: d + "T19:00:00Z",
            type: platform === "instagram" ? (rnd() > .4 ? "REELS" : "CAROUSEL_ALBUM") : platform === "youtube" ? "SHORT" : "VIDEO",
            title: ["Post de ejemplo: lanzamiento", "Post de ejemplo: detrás de cámaras", "Post de ejemplo: Heavy Rotation", "Post de ejemplo: snippet", "Post de ejemplo: estudio", "Post de ejemplo: directo"][i % 6],
            url: "#", thumbnail_url: null, views: pv, likes: Math.round(pv * (.05 + rnd() * .06)), comments: Math.round(pv * .004),
            shares: Math.round(pv * .006), saves: platform === "instagram" ? Math.round(pv * .008) : null });
        }
      });
    }
    const now = new Date().toISOString();
    return {
      accounts: accounts.map(([id, platform, handle, display_name]) => ({ id, platform, handle, display_name, active: true })),
      metrics, posts,
      status: Object.fromEntries(accounts.map(([id]) => [id, { last_ok_at: now, last_run_at: now, expires_at: addDays(end, 40) }])),
      lastRun: { started_at: now, ok: true },
    };
  }

  boot();
})();
