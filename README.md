# DELAV STATS: panel de estadísticas de DE LA V Records

Web propia con los números de las redes de **DE LA V Records** (Instagram, TikTok y YouTube). Sustituye a Metricool **sin límites premium y gratis**. Se actualiza sola cada mañana, y para enseñarla **basta con compartir el enlace**: sin cuentas, sin contraseñas, sin emails.

| Red | Qué se guarda (automático) |
|---|---|
| **Instagram** | Seguidores, visualizaciones, alcance, interacciones, me gusta, comentarios, compartidos, guardados y visitas al perfil, día a día. Cada publicación con sus números |
| **TikTok** | Seguidores, me gusta totales y nº de vídeos. Visualizaciones e interacciones diarias calculadas por diferencia. Cada vídeo |
| **YouTube** | Suscriptores, visualizaciones, minutos vistos, me gusta, comentarios, compartidos y suscriptores ganados/perdidos. Cada vídeo |

## Cómo funciona

```
 Instagram ┐
 TikTok    ├─►  GitHub Actions (cada día ~06:15)  ─►  Supabase (base de datos)  ─►  Web del panel (GitHub Pages)
 YouTube   ┘      collector/run.py                     supabase/schema.sql          web/   ← compartes este enlace
```

- **Supabase** (gratis): guarda los números y los tokens de las APIs.
- **GitHub Actions** (gratis): cada mañana pide los números a las APIs y los guarda.
- **Web del panel** (GitHub Pages, gratis): KPIs, gráficas, tabla de cuentas, mejores publicaciones y exportación a CSV.

**Seguridad:** la web es de **solo lectura**. Quien tenga el enlace ve las estadísticas, pero no puede cambiar nada ni ver los tokens, porque eso solo lo hace el recolector con la clave secreta. Ten en cuenta que el enlace es fácil de adivinar (`usuario.github.io/delav-stats`), así que trátalo como semipúblico.

Para ver el panel con datos inventados, abre `web/index.html?demo=1`.

---

## Puesta en marcha (unas 2 horas la primera vez)

Necesitas: cuenta de **GitHub**, cuenta de **Supabase**, **Python 3.10+** en el Mac (`python3 --version`) y acceso a las cuentas de DELAV en Instagram, TikTok y YouTube.

### 1. Supabase (base de datos)
1. Entra en [supabase.com](https://supabase.com) y crea un proyecto (`delav-stats`, región **Europe**).
2. **SQL Editor → New query**: pega todo `supabase/schema.sql` y pulsa **Run**.
3. **Project Settings → API**: apunta la **Project URL**, la **anon key** (pública, para la web) y la **service_role key** (secreta, no la compartas).

### 2. GitHub (recolector diario + web)
1. Crea un repositorio **público** llamado `delav-stats` y sube esta carpeta tal cual. Con la cuenta gratis, GitHub Pages solo publica repos públicos. En el código no hay ningún secreto.
2. Edita `web/config.js` y pon la URL de Supabase y la **anon key**.
3. **Settings → Pages → Source: GitHub Actions**. Al subir los cambios se publica la web en `https://TU-USUARIO.github.io/delav-stats/`. **Ese es el enlace que compartes.**
4. **Settings → Secrets and variables → Actions → New repository secret**, uno por cada valor:
   `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`.

### 3. Preparar el Mac para conectar las cuentas
```bash
cd ~/Desktop/Work/delav-stats/collector
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # y rellénalo con las mismas claves
```

### 4. Instagram (@delav.records)
1. La cuenta tiene que ser **profesional** (Empresa o Creador). Se cambia en la app: *Configuración → Tipo de cuenta*.
2. En [developers.facebook.com](https://developers.facebook.com) → **Crear app** → caso de uso *"Administrar mensajes y contenido en Instagram"* → añade **Instagram → API con inicio de sesión de Instagram**.
3. En **Roles de la app → Evaluadores de Instagram**, añade @delav.records y acepta la invitación desde Instagram (*Configuración → Apps y sitios web → Invitaciones de evaluador*).
4. En **Instagram → Configuración de la API → Generar tokens de acceso**, pulsa *Añadir cuenta*, entra con @delav.records y copia el token.
5. `python conectar.py instagram --token IGAA...`

La app puede quedarse en **modo desarrollo** porque solo lee vuestra cuenta. El token dura 60 días y **el recolector lo renueva solo**.

### 5. TikTok
1. En [developers.tiktok.com](https://developers.tiktok.com) → **Manage apps → Connect an app**.
2. Añade **Login Kit** (plataforma *Web*) con *Redirect URI* = `https://TU-USUARIO.github.io/delav-stats/conectar.html`, y los permisos `user.info.basic`, `user.info.profile`, `user.info.stats` y `video.list`.
3. Prueba primero en **Sandbox**, con la cuenta de DELAV como *target user*. Para dejarla fija, envía la app a revisión. TikTok pide URL de política de privacidad y términos (sirven páginas sencillas en la web de DELAV) y un vídeo corto del login.
4. Rellena `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` y `TIKTOK_REDIRECT_URI` en el `.env` y ejecuta `python conectar.py tiktok`. Se abre TikTok, aceptas, y la página «Conectar» te da un código para pegar en la terminal. La conexión dura **1 año**: el panel avisa cuando quede poco.

### 6. YouTube
1. En [console.cloud.google.com](https://console.cloud.google.com) crea un proyecto y **habilita** *YouTube Data API v3* y *YouTube Analytics API*.
2. **Pantalla de consentimiento OAuth**: tipo *Externo*, con los scopes `youtube.readonly` y `yt-analytics.readonly`.
3. **Importante:** pulsa **Publicar app** (*En producción*). Si se queda en *Prueba*, Google corta el acceso **cada 7 días**. Al conectar saldrá un aviso de app no verificada: *Configuración avanzada → Ir a…*.
4. **Credenciales → Crear ID de cliente OAuth → App de escritorio**. Copia el ID y el secreto al `.env`.
5. `python conectar.py youtube` (entra con la cuenta de Google dueña del canal).

### 7. Primera recogida
- En GitHub: **Actions → Recolectar estadísticas → Run workflow** (1-2 minutos). Después abre la web.
- `python conectar.py estado` muestra cómo está cada cuenta, igual que la columna *Estado* del panel.
- **Último mes de Instagram:** la primera vez, ejecuta `IG_DAYS_BACK=28 python run.py --solo instagram`.

### 8. Traer el histórico de Metricool
Exporta los datos de Metricool, pásalos a un CSV con estas columnas e impórtalo desde el Mac:

```
fecha,red,cuenta,metrica,valor
2026-11-01,instagram,delav.records,followers,1520
2026-11-01,tiktok,delav.records,views,3400
```
```bash
python conectar.py importar historico_metricool.csv
```
Acepta `;` o `,` como separador, fechas `2026-11-01` o `01/11/2026` y números con punto de miles (`1.520`). Métricas válidas: `followers`, `views`, `reach`, `interactions`, `likes`, `comments`, `shares`, `saves`, `profile_views`, `posts_total`, `watch_minutes`, `followers_gained` y `followers_lost`.

---

## Límites que conviene saber
- **Instagram:** algunas métricas no salen en cuentas con menos de 100 seguidores.
- **TikTok:** no da visualizaciones diarias de la cuenta. Se calculan restando los totales de los vídeos de un día a otro: el primer día solo hay foto y a partir del segundo ya hay datos diarios.
- **YouTube:** Analytics tarda 2-3 días en consolidar, y el recolector repasa siempre la última semana.

## Estructura
```
supabase/schema.sql          tablas y seguridad (web pública de solo lectura; tokens ocultos)
collector/run.py             recogida diaria
collector/instagram.py · tiktok.py · youtube.py    un recolector por red
collector/conectar.py        conectar cuentas, importar CSV, ver estado
web/                         la web del panel (index.html, app.js, styles.css, config.js, conectar.html, img/)
.github/workflows/           recolectar.yml (cada día) y panel.yml (publica la web)
tests/                       pruebas sin conexión: python tests/test_collectors.py
```
