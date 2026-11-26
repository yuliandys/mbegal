#!/usr/bin/env python3
"""
Sniffer Mbegal — menangkap stream video (HLS .m3u8 / DASH .mpd / file langsung)
dari halaman web dengan Chromium (Playwright), mengikuti blueprint Grabber:
- putar video otomatis, tutup banner cookie, klik tombol play
- tangkap request jaringan; playlist yang disamarkan dikenali dari isinya
- mode Smart (tembus iklan): blokir host iklan, klik Skip Ad, buang overlay,
  utamakan stream terpanjang (iklan biasanya < 45 detik)
- pilih kualitas tertinggi: klik pilihan kualitas di player + ukur resolusi
  tiap kandidat (probe) lalu urutkan
- deteksi DRM: playlist ber-DRM ditandai dan dilewati

Butuh: pip install playwright + playwright install chromium.
Bila Playwright/Chromium tidak ada, AVAILABLE=False dan pemanggil
harus jatuh ke jalur yt-dlp biasa.
"""
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen

try:
    from playwright.sync_api import sync_playwright
    AVAILABLE = True
except Exception:
    AVAILABLE = False

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
MAIN_MIN = 120  # detik; stream >= ini dianggap konten utama, di bawahnya dicurigai iklan

PLAYLIST_RE = re.compile(r"\.(m3u8|mpd)(\?|$)", re.I)
SEGMENT_RE = re.compile(r"\.(m4s|ts)(\?|$)|seg_", re.I)
FILE_RE = re.compile(r"\.(mp4|mkv|mov|avi|webm|m4v|ts)\s*$", re.I)
DIRECT_CT = ("video/mp4", "video/webm", "video/x-matroska")
DRM_PAT = re.compile(r"widevine|playready|fairplay|skd://|ContentProtection|streamingkeydelivery", re.I)
AD_HOST_RE = re.compile(r"doubleclick|googlesyndication|imasdk|2mdn|taboola|popads|propellerads|exoclick|adsterra|hilltopads|criteo|pubmatic|mgid|monetag|googleads|adservice|adsystem", re.I)
AD_PATH_RE = re.compile(r"(^|[/_.-])(vast|vmap|vpaid|preroll|midroll|postroll|adserver|advert(s|ising)?|ads?)([/_.-]|$)", re.I)

PLAY_SELECTORS = [".jw-icon-display", ".vjs-big-play-button", ".plyr__control--overlaid",
                  ".play-button", "[class*='play-btn' i]", "[class*='big-play' i]",
                  ".xgplayer-start", ".art-state", ".dplayer-play-icon",
                  "button[aria-label*='play' i]"]
STEALTH_JS = "navigator.webdriver = undefined; window.chrome = {runtime:{}};"

JS_PLAY = """() => { document.querySelectorAll('video').forEach(v => { try { v.muted = true; const p = v.play(); if (p) p.catch(()=>{}); } catch(e){} }); }"""
JS_DISMISS = """() => {
  const words = ['accept all','accept','setuju','izinkan semua','allow all','agree','i agree','ok','ya','got it','mengerti'];
  const boxes = document.querySelectorAll('[id*=cookie i],[class*=cookie i],[id*=consent i],[class*=consent i],[aria-label*=cookie i]');
  let clicked = false;
  boxes.forEach(b => { b.querySelectorAll('button, a, [role=button]').forEach(el => {
    const t = (el.textContent||'').trim().toLowerCase();
    if (words.includes(t)) { el.click(); clicked = true; }
  }); });
  document.querySelectorAll('#onetrust-accept-btn-handler, .cc-allow, [data-cookiebanner=accept]').forEach(el => { el.click(); clicked = true; });
  return clicked;
}"""
JS_SKIP = """() => {
  document.querySelectorAll('button, a, div, span').forEach(el => {
    const t = (el.textContent||'').trim().toLowerCase();
    if (/^(skip ad|skip ads|lewati iklan|skip)$/.test(t) || (el.className||'').toString().toLowerCase().includes('skip')) { try { el.click(); } catch(e){} }
  });
  document.querySelectorAll('ins.adsbygoogle').forEach(e => e.remove());
  document.querySelectorAll('body *').forEach(el => {
    const s = getComputedStyle(el);
    if ((s.position === 'fixed' || s.position === 'absolute') && parseInt(s.zIndex||'0') >= 50) {
      const r = el.getBoundingClientRect();
      if (r.width * r.height >= innerWidth * innerHeight * 0.7 && !el.querySelector('video') && !(el.className||'').toString().toLowerCase().includes('player')) el.remove();
    }
  });
}"""
JS_QUALITY = """() => {
  function parseLabel(t){ t = (t||'').toLowerCase().trim();
    let m = t.match(/^(\\d{3,4})\\s*p?\\b/); if (m) return parseInt(m[1]);
    if (/(4k|uhd)/.test(t)) return 2160; if (/(2k|qhd)/.test(t)) return 1440;
    if (/(fhd|full hd)/.test(t)) return 1080; if (/^hd/.test(t)) return 720; return 0; }
  try { if (window.jwplayer) { const jw = window.jwplayer(); const lv = jw.getQualityLevels && jw.getQualityLevels();
    if (lv && lv.length) { let bi = 0, bh = -1; lv.forEach((l,i)=>{ if ((l.height||0) > bh) { bh = l.height; bi = i; } });
      jw.setCurrentQuality(bi); return 'JW ' + bh + 'p'; } } } catch(e){}
  try { const h = window.hls || (window.player && window.player.hls) || window.hlsPlayer;
    if (h && h.levels) { let bi = 0, bh = -1; h.levels.forEach((l,i)=>{ if ((l.height||0) > bh) { bh = l.height; bi = i; } });
      h.currentLevel = bi; return 'hls.js ' + bh + 'p'; } } catch(e){}
  let best = null, bestVal = 0;
  document.querySelectorAll('select').forEach(sel => { [...sel.options].forEach(o => { const v = parseLabel(o.text); if (v > bestVal) { bestVal = v; best = () => { sel.value = o.value; sel.dispatchEvent(new Event('change',{bubbles:true})); }; } }); });
  if (best) { best(); return 'select ' + bestVal + 'p'; }
  const candidates = [];
  document.querySelectorAll('button, li, span, div').forEach(el => { const v = parseLabel(el.textContent); if (v >= 360 && el.children.length === 0 && !el.closest('a[href]')) candidates.push([v, el]); });
  if (candidates.length) { candidates.sort((a,b)=>b[0]-a[0]); candidates[0][1].click(); return 'menu ' + candidates[0][0] + 'p'; }
  return '';
}"""

def fetch_text(url, headers=None, limit=300_000):
    req = Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urlopen(req, timeout=12) as r:
        return r.read(limit).decode("utf-8", errors="ignore")

def has_drm(url, headers=None):
    try:
        return bool(DRM_PAT.search(fetch_text(url, headers)))
    except Exception:
        return False

def probe_candidate(c):
    """Isi c['height'] & c['duration'] sebisa mungkin."""
    url, kind = c["url"], c["kind"]
    try:
        if kind == "playlist" and ".m3u8" in url:
            txt = fetch_text(url, c.get("headers"))
            hs = [int(h) for h in re.findall(r"RESOLUTION=\d+x(\d+)", txt)]
            c["height"] = max(hs) if hs else 5000  # master tanpa RESOLUTION dianggap terbaik
            durs = [float(x) for x in re.findall(r"#EXTINF:([\d.]+)", txt)]
            if durs:
                c["duration"] = sum(durs)
        elif kind == "playlist" and ".mpd" in url:
            txt = fetch_text(url, c.get("headers"))
            hs = [int(h) for h in re.findall(r'height="(\d+)"', txt)]
            c["height"] = max(hs) if hs else 0
            m = re.search(r'mediaPresentationDuration="PT(?:(\d+)H)?(?:(\d+)M)?([\d.]+)S"', txt)
            if m:
                c["duration"] = int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3))
        else:
            out = subprocess.run(["ffmpeg", "-i", url], capture_output=True, text=True, timeout=20,
                                 env=None).stderr
            m = re.search(r"(\d{2,4})x(\d{2,4})", out)
            if m:
                c["height"] = int(m.group(2))
            m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out)
            if m:
                c["duration"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return c

def rank_candidates(cands, smart=False):
    rank = {"named": -1, "playlist_master": 0, "playlist": 1, "direct": 2}
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(probe_candidate, cands))
    def key(c):
        r = rank.get(c.get("rank_kind", c["kind"]), 3)
        h = c.get("height") or 0
        d = c.get("duration")
        if smart:
            dclass = 0 if (d is not None and d >= MAIN_MIN) else (1 if d is None else 2)
            return (dclass, -h, -(d or 0), r)
        return (-h, r)
    return sorted(cands, key=key)

def _total_size(headers):
    cr = headers.get("content-range", "")
    m = re.search(r"/(\d+)\s*$", cr)
    if m:
        return int(m.group(1))
    try:
        return int(headers.get("content-length", 0))
    except Exception:
        return 0

def sniff_once(url, smart=False, headless=True, log=lambda m: None, deadline_s=None):
    from playwright.sync_api import sync_playwright as sp
    hits = {}       # url -> candidate
    req_headers = {}
    seen = []
    first_hit_at = [0.0]
    quality_at = [0.0]

    def add(u, kind, headers):
        if u in hits:
            return
        hdrs = {}
        src = req_headers.get(u, {})
        for k in ("referer", "origin", "user-agent"):
            if src.get(k):
                hdrs[k.capitalize()] = src[k]
        hits[u] = {"url": u, "kind": kind, "headers": hdrs,
                   "rank_kind": "playlist_master" if ("master" in u.lower() and kind == "playlist") else kind}
        if not first_hit_at[0]:
            first_hit_at[0] = time.time()
        log(f"Sniffer: ketemu kandidat {kind}: {u[:90]}")

    timeout = deadline_s or (60 if smart else 35)
    with sp() as p:
        browser = p.chromium.launch(headless=headless, args=[
            "--disable-blink-features=AutomationControlled",
            "--autoplay-policy=no-user-gesture-required", "--mute-audio"])
        ctx = browser.new_context(user_agent=UA, viewport={"width": 1280, "height": 720})
        ctx.add_init_script(STEALTH_JS)
        if smart:
            ctx.add_init_script("window.open = () => null;")
            def _route(route):
                req = route.request
                # Navigasi dokumen utama TIDAK pernah dicegat — URL halaman
                # sendiri bisa mengandung kata "ad" (mis. /ad-page.html).
                if req.is_navigation_request() and req.frame.parent_frame is None:
                    return route.continue_()
                if AD_HOST_RE.search(req.url) or AD_PATH_RE.search(req.url):
                    if req.is_navigation_request():
                        return route.fulfill(status=204, body="")
                    return route.abort()
                return route.continue_()
            ctx.route("**/*", _route)
        page = ctx.new_page()
        ctx.on("page", lambda pg: pg.close() if pg != page else None)

        def on_request(req):
            seen.append(req.url)
            if len(seen) > 40:
                seen.pop(0)
            req_headers[req.url] = {k.lower(): v for k, v in req.headers.items()}
            if smart and req.frame and req.frame.page is not page:
                return
            if PLAYLIST_RE.search(req.url):
                add(req.url, "playlist", req.headers)

        def on_response(resp):
            try:
                if resp.status not in (200, 206):
                    return
                u = resp.url
                if smart and resp.request.frame and resp.request.frame.page is not page:
                    return
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                ct = hdrs.get("content-type", "")
                size = _total_size(hdrs)
                rt = resp.request.resource_type
                if "mpegurl" in ct or "dash+xml" in ct or PLAYLIST_RE.search(u):
                    add(u, "playlist", resp.request.headers)
                elif rt == "media" and not SEGMENT_RE.search(u) and size > 1_000_000:
                    add(u, "direct", resp.request.headers)
                elif ct.split(";")[0].strip() in DIRECT_CT and not SEGMENT_RE.search(u) and size > 1_000_000:
                    add(u, "direct", resp.request.headers)
                elif rt in ("xhr", "fetch", "other") and size < 2_000_000:
                    try:
                        body = resp.body()[:64]
                        if body.startswith(b"#EXTM3U") or body.startswith(b"<MPD"):
                            add(u, "playlist", resp.request.headers)
                    except Exception:
                        pass
            except Exception:
                pass

        page.on("request", on_request)
        page.on("response", on_response)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        except Exception as e:
            log(f"Sniffer: goto peringatan: {str(e)[:120]}")

        start = time.time()
        dismiss_count = 0
        tick = 0
        hijack_returns = [0]
        orig_host = re.sub(r"^https?://", "", url).split("/")[0]
        while time.time() - start < timeout:
            tick += 1
            try:
                if smart and hijack_returns[0] < 3:
                    cur_host = re.sub(r"^https?://", "", page.url).split("/")[0]
                    if cur_host and cur_host != orig_host:
                        hijack_returns[0] += 1
                        log(f"Sniffer: tab dibajak ke {cur_host} — kembali ke halaman asal ({hijack_returns[0]}/3)")
                        try:
                            page.goto(url, wait_until="domcontentloaded", timeout=20_000)
                        except Exception:
                            pass
                if dismiss_count < 6 and page.evaluate(JS_DISMISS):
                    dismiss_count += 1
                if smart:
                    for fr in page.frames:
                        try:
                            fr.evaluate(JS_SKIP)
                        except Exception:
                            pass
                for fr in page.frames:
                    try:
                        fr.evaluate(JS_PLAY)
                    except Exception:
                        pass
                if tick % 2 == 1:
                    for sel in PLAY_SELECTORS:
                        try:
                            el = page.query_selector(sel)
                            if el:
                                el.click(timeout=800)
                                break
                        except Exception:
                            pass
                if tick in (3, 5, 8) and not quality_at[0]:
                    for fr in page.frames:
                        try:
                            r = fr.evaluate(JS_QUALITY)
                        except Exception:
                            r = ""
                        if r:
                            quality_at[0] = time.time()
                            log(f"Sniffer: kualitas tertinggi dipilih via {r}")
                            break
            except Exception:
                pass
            # kondisi berhenti
            if first_hit_at[0]:
                age = time.time() - first_hit_at[0]
                elapsed = time.time() - start
                if smart:
                    strong = False
                    for c in list(hits.values()):
                        probe_candidate(c)
                        if (c.get("duration") or 0) >= MAIN_MIN:
                            strong = True
                            break
                    if (strong and age >= 3) or (hits and elapsed >= 40):
                        break
                else:
                    settled = quality_at[0] and (time.time() - quality_at[0] >= 7)
                    if age >= 3 and (tick >= 5 and (settled or tick >= 10)):
                        break
            page.wait_for_timeout(1200)

        # lengkapi cookie dari browser untuk tiap kandidat
        try:
            cookies = ctx.cookies()
            by_domain = {}
            for ck in cookies:
                by_domain.setdefault(ck["domain"].lstrip("."), []).append(f"{ck['name']}={ck['value']}")
            for c in hits.values():
                from urllib.parse import urlparse as up
                dom = up(c["url"]).hostname or ""
                for d, parts in by_domain.items():
                    if dom == d or dom.endswith("." + d):
                        c["headers"]["Cookie"] = "; ".join(parts)
                        break
        except Exception:
            pass
        browser.close()
    if not hits:
        for s in seen[-6:]:
            log(f"Sniffer: request terakhir terlihat: {s[:100]}")
    return list(hits.values())

def sniff(url, smart=False, log=lambda m: None):
    """Dua percobaan: headless dulu, lalu jendela terlihat (bila bisa)."""
    if not AVAILABLE:
        log("Sniffer: Playwright/Chromium belum terpasang (install-sniffer)")
        return []
    cands = sniff_once(url, smart=smart, headless=True, log=log)
    if cands:
        return cands
    log("Sniffer: percobaan headless kosong, coba jendela terlihat...")
    try:
        return sniff_once(url, smart=smart, headless=False, log=log)
    except Exception as e:
        log(f"Sniffer: mode terlihat tidak bisa di lingkungan ini: {str(e)[:120]}")
        return []

URL_KEYS_SKIP = re.compile(r"thumb|icon|image|avatar|cover|poster|preview|subtitle|share", re.I)

def _first_url(obj):
    best = ""
    for k, v in obj.items():
        if isinstance(v, str) and v.startswith(("http://", "https://", "/")):
            if URL_KEYS_SKIP.search(k):
                continue
            if re.search(r"\.(mp4|mkv|mov|webm|m4v|m3u8|mpd|ts)(\?|$)", v, re.I) or "url" in k.lower() or "download" in k.lower():
                return v
            if not best and v.startswith(("http://", "https://")):
                best = v
    return best

def extract_json_files(data, page_url, out, seen, depth=0):
    """Cari entri file video di JSON (rekursif, maks kedalaman 8) ala Grabber."""
    if depth > 8:
        return
    if isinstance(data, list):
        for it in data:
            extract_json_files(it, page_url, out, seen, depth + 1)
    elif isinstance(data, dict):
        name = ""
        for k in ("name", "file_name", "filename", "title"):
            v = data.get(k)
            if isinstance(v, str) and v:
                name = v
                break
        mime = str(data.get("mime") or data.get("mimeType") or data.get("type") or "")
        is_folder = data.get("kind") == "drive#folder"
        if name and not is_folder and (FILE_RE.search(name.split("?")[0]) or mime.startswith("video/")):
            u = _first_url(data)
            if u:
                from urllib.parse import urljoin
                u = urljoin(page_url, u)
                if u not in seen:
                    seen.add(u)
                    thumb = ""
                    for k, v in data.items():
                        if isinstance(v, str) and re.search(r"thumb|cover|poster", k, re.I):
                            thumb = urljoin(page_url, v)
                            break
                    size = 0
                    for k in ("size", "filesize", "file_size", "bytes"):
                        if isinstance(data.get(k), (int, float)):
                            size = int(data[k])
                            break
                    out.append({"name": name, "url": u, "size": size, "kind": "file", "thumb": thumb, "pick": ""})
        for v in data.values():
            if isinstance(v, (dict, list)):
                extract_json_files(v, page_url, out, seen, depth + 1)

def sniff_pick(url, name, log=lambda m: None):
    """Mode pick: buka halaman daftar file, klik nama file tertentu, tangkap stream-nya.
    Tidak klik acak — hanya teks yang sama dengan nama file (maks 3 percobaan)."""
    if not AVAILABLE:
        return []
    def attempt(headless):
        hits = {}
        req_headers = {}
        def add(u, kind, headers):
            if u in hits:
                return
            hdrs = {}
            src = req_headers.get(u, {})
            for k in ("referer", "origin", "user-agent"):
                if src.get(k):
                    hdrs[k.capitalize()] = src[k]
            hits[u] = {"url": u, "kind": kind, "headers": hdrs, "rank_kind": "named"}
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=headless, args=[
                "--disable-blink-features=AutomationControlled",
                "--autoplay-policy=no-user-gesture-required", "--mute-audio"])
            ctx = browser.new_context(user_agent=UA, viewport={"width": 1280, "height": 720})
            ctx.add_init_script(STEALTH_JS)
            page = ctx.new_page()
            def on_request(req):
                req_headers[req.url] = {k.lower(): v for k, v in req.headers.items()}
            def on_response(resp):
                try:
                    if resp.status not in (200, 206):
                        return
                    u = resp.url
                    hdrs = {k.lower(): v for k, v in resp.headers.items()}
                    ct = hdrs.get("content-type", "")
                    size = _total_size(hdrs)
                    rt = resp.request.resource_type
                    if "mpegurl" in ct or "dash+xml" in ct or PLAYLIST_RE.search(u):
                        add(u, "playlist", resp.request.headers)
                    elif rt in ("xhr", "fetch") and "json" in ct and size < 2_000_000:
                        try:
                            txt = resp.text()
                            if name in txt:
                                for mu in re.findall(r'https?://[^"\\\s]+?\.(?:m3u8|mpd|mp4|webm|mkv)(?:\?[^"\\\s]*)?', txt):
                                    add(mu, "playlist" if re.search(r"\.(m3u8|mpd)", mu) else "direct", resp.request.headers)
                                    log(f"Pick: bukti JSON menyebut {name} -> {mu[:90]}")
                        except Exception:
                            pass
                    elif rt == "media" and not SEGMENT_RE.search(u) and size > 1_000_000:
                        add(u, "direct", resp.request.headers)
                except Exception:
                    pass
            page.on("request", on_request)
            page.on("response", on_response)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            except Exception as e:
                log(f"Pick: goto peringatan: {str(e)[:120]}")
            page.wait_for_timeout(2500)
            hits.clear()  # hanya hit SETELAH klik yang dihitung
            for att in range(1, 4):
                clicked = False
                for exact in (True, False):
                    try:
                        loc = page.get_by_text(name, exact=exact).first
                        if loc.count() > 0:
                            if att % 2 == 0:
                                loc.dblclick(timeout=3000)
                            else:
                                loc.click(timeout=3000)
                            clicked = True
                            break
                    except Exception:
                        pass
                log(f"Pick: percobaan klik {att} untuk '{name}' -> {'berhasil' if clicked else 'tidak ketemu'}")
                if not clicked:
                    break
                page.wait_for_timeout(4000)
                for fr in page.frames:
                    try:
                        fr.evaluate(JS_PLAY)
                    except Exception:
                        pass
                page.wait_for_timeout(4000)
                if hits:
                    break
            browser.close()
        return list(hits.values())
    cands = attempt(True)
    if cands:
        return cands
    try:
        return attempt(False)
    except Exception as e:
        log(f"Pick: mode terlihat tidak bisa: {str(e)[:120]}")
        return []

def scan_browser(url, log=lambda m: None):
    """Pindai versi browser: buka halaman, kumpulkan link/berkas video dari DOM + jaringan."""
    if not AVAILABLE:
        return []
    items, seen = [], set()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            "--disable-blink-features=AutomationControlled",
            "--autoplay-policy=no-user-gesture-required", "--mute-audio"])
        ctx = browser.new_context(user_agent=UA, viewport={"width": 1280, "height": 720})
        ctx.add_init_script(STEALTH_JS)
        page = ctx.new_page()

        def on_response(resp):
            try:
                if resp.status not in (200, 206):
                    return
                u = resp.url
                ct = (resp.headers.get("content-type") or "").split(";")[0].strip()
                size = _total_size({k.lower(): v for k, v in resp.headers.items()})
                if (FILE_RE.search(u.split("?")[0]) or ct in DIRECT_CT or PLAYLIST_RE.search(u)) and u not in seen:
                    seen.add(u)
                    name = u.split("/")[-1].split("?")[0] or u
                    items.append({"name": name, "url": u, "size": size, "kind": "file", "thumb": "", "pick": ""})
                elif "json" in ct and size < 2_000_000 and resp.request.resource_type in ("xhr", "fetch"):
                    try:
                        extract_json_files(resp.json(), url, items, seen)
                    except Exception:
                        pass
            except Exception:
                pass

        page.on("response", on_response)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            page.wait_for_timeout(3500)
            for _ in range(3):
                page.mouse.wheel(0, 1600)
                page.wait_for_timeout(900)
            found = page.evaluate("""() => {
              const out = [];
              document.querySelectorAll('a[href], video[src], source[src]').forEach(el => {
                const u = el.href || el.src || '';
                const t = (el.textContent||'').trim();
                if (!u) return;
                let thumb = '';
                const card = el.closest('div,li,tr,article');
                if (card) { const img = card.querySelector('img'); if (img) thumb = img.src || '';
                  if (!thumb) { const bg = getComputedStyle(card).backgroundImage; const mm = bg.match(/url\\(["']?(.+?)["']?\\)/); if (mm) thumb = mm[1]; } }
                out.push({url: u, text: t.slice(0,120), thumb: thumb,
                          card: card && card.innerText ? card.innerText.slice(0,160) : ''});
              });
              return out;
            }""")
            for f in found:
                u = f["url"]
                nm = f["text"] if (f["text"] and (FILE_RE.search(f["text"]) or PLAYLIST_RE.search(f["text"]))) else ""
                if not (FILE_RE.search(u.split("?")[0]) or PLAYLIST_RE.search(u) or nm):
                    continue
                name = nm or (u.split("/")[-1].split("?")[0] or u)
                if any(it["name"] == name for it in items):
                    continue
                size = 0
                m = re.search(r"(\d+(?:[.,]\d+)?)\s*(GB|MB|KB)", f.get("card") or "")
                if m:
                    mult = {"GB": 1 << 30, "MB": 1 << 20, "KB": 1 << 10}[m.group(2)]
                    size = int(float(m.group(1).replace(",", ".")) * mult)
                items.append({"name": name, "url": u, "size": size, "kind": "file",
                              "thumb": f.get("thumb") or "", "pick": ""})
            # URL yang dipakai >1 nama berbeda = tidak bisa dipercaya -> mode pick
            from collections import Counter
            url_names = {}
            for it in items:
                if it.get("url"):
                    url_names.setdefault(it["url"], set()).add(it["name"])
            for it in items:
                if it.get("url") and len(url_names.get(it["url"], ())) > 1:
                    it["pick"] = it["name"]
                    it["url"] = ""
                    log(f"Pindai: '{it['name']}' berbagi URL dengan item lain -> mode pick (klik nama)")
        except Exception as e:
            log(f"Pindai browser: {str(e)[:150]}")
        browser.close()
    return items
