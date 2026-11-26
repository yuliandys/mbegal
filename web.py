#!/usr/bin/env python3
"""
Mbegal Web — server lokal untuk Video Downloader (v3, semua fitur ala Grabber)
Zero-dependency selain yt-dlp (+ Playwright opsional untuk Sniffer).
Jalan: ./start-web.sh lalu buka http://localhost:8090

Alur job v3 (seperti Grabber):
  stream manual -> kandidat langsung
  smart -> sniffer dulu; biasa -> yt-dlp langsung, gagal -> sniffer
  tiap kandidat playlist dicek DRM, diurutkan kualitas tertinggi,
  mode smart membuang hasil < 45 detik (iklan) bila masih ada kandidat lain.
  Unduhan masuk folder _tmp_<job> sendiri, dipaksa jadi .mp4 (ensure_mp4),
  dicek kembar (fingerprint), lalu dipindah ke downloads/.

Fitur: antrean maks 2, log per job, password opsional (password.txt /
VDL_PASSWORD), cek Host anti-rebinding, POST wajib JSON, pindai halaman
(ringan + versi browser), catatan online (notes.json), cookie dari browser.

Env: PORT=8090 HOST=0.0.0.0 VDL_DOWNLOADS=downloads VDL_PASSWORD=... VDL_MAX_PARALLEL=2
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse, parse_qs, urljoin
from urllib.request import Request, urlopen

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
# Bila jalan dari arsip satu file (.pyz), folder public tidak ada di disk:
# aset dibaca dari dalam arsip, data (downloads/notes/password) di folder kerja.
ON_DISK = os.path.isdir(os.path.join(BASE, "public"))
DATA_DIR = BASE if ON_DISK else os.getcwd()
PUBLIC = os.path.join(BASE, "public") if ON_DISK else None
ZIP_STATIC = None
if not ON_DISK:
    try:
        import zipfile as _zf
        if _zf.is_zipfile(sys.argv[0]):
            ZIP_STATIC = _zf.ZipFile(sys.argv[0])
    except Exception:
        ZIP_STATIC = None
DOWNLOADS = os.path.abspath(os.environ.get("VDL_DOWNLOADS", os.path.join(DATA_DIR, "downloads")))
PORT = int(os.environ.get("PORT", "8090"))
HOST = os.environ.get("HOST", "0.0.0.0")
MAX_PARALLEL = int(os.environ.get("VDL_MAX_PARALLEL", "2"))
NOTES_FILE = os.path.join(DATA_DIR, "notes.json")
os.makedirs(DOWNLOADS, exist_ok=True)
# bersihkan sisa folder kerja lama
for _d in os.listdir(DOWNLOADS):
    if _d.startswith("_tmp_"):
        shutil.rmtree(os.path.join(DOWNLOADS, _d), ignore_errors=True)

try:
    import sniffer
    SNIFFER_OK = bool(sniffer.AVAILABLE)
except Exception:
    sniffer = None
    SNIFFER_OK = False

try:
    import terabox
    TERABOX_OK = True
except Exception:
    terabox = None
    TERABOX_OK = False

TERABOX_COOKIE_FILE = os.path.join(DATA_DIR, "terabox-cookie.json")

def load_terabox_cookie():
    for var in ("TERABOX_COOKIE", "MBEGAL_TERABOX_COOKIE"):
        v = os.environ.get(var, "").strip()
        if v:
            return v
    try:
        with open(TERABOX_COOKIE_FILE, encoding="utf-8") as f:
            return (json.load(f).get("cookie") or "").strip()
    except Exception:
        pass
    try:
        with open(os.path.join(DATA_DIR, "terabox-cookie.txt"), encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""

def save_terabox_cookie(cookie):
    cookie = (cookie or "").strip()
    tmp = TERABOX_COOKIE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"cookie": cookie}, f)
    os.replace(tmp, TERABOX_COOKIE_FILE)
    try:
        os.chmod(TERABOX_COOKIE_FILE, 0o600)
    except Exception:
        pass


def find_ffmpeg():
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None

FFMPEG = find_ffmpeg()

def load_password():
    pw = os.environ.get("VDL_PASSWORD", "").strip()
    if pw:
        return pw
    pf = os.path.join(DATA_DIR, "password.txt")
    if os.path.isfile(pf):
        try:
            return open(pf, encoding="utf-8-sig").read().strip()
        except Exception:
            return ""
    return ""

PASSWORD = load_password()

try:
    from yt_dlp import YoutubeDL
    YTDLP_OK = True
except ImportError:
    YTDLP_OK = False

QUALITY_FORMATS = {
    "best":  "bestvideo+bestaudio/best",
    "2160":  "bestvideo[height<=2160]+bestaudio/best[height<=2160]",
    "1440":  "bestvideo[height<=1440]+bestaudio/best[height<=1440]",
    "1080":  "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
    "720":   "bestvideo[height<=720]+bestaudio/best[height<=720]",
    "480":   "bestvideo[height<=480]+bestaudio/best[height<=480]",
    "360":   "bestvideo[height<=360]+bestaudio/best[height<=360]",
    "worst": "worstvideo+worstaudio/worst",
}
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

jobs = {}
jobs_lock = threading.Lock()
slots = threading.Semaphore(MAX_PARALLEL)
notes_lock = threading.Lock()

def clean_msg(s):
    return ANSI_RE.sub("", str(s))[:400]

def job_log(job, msg):
    job["log"].append(f"{datetime.now().strftime('%H:%M:%S')}  {msg}")
    if len(job["log"]) > 60:
        job["log"] = job["log"][-60:]

def new_job(url, quality="best", audio=False, stream="", referer="", browser="", smart=False, pick=""):
    jid = uuid.uuid4().hex[:10]
    job = {
        "id": jid, "url": url, "quality": quality, "audio": bool(audio),
        "stream": stream or "", "referer": referer or "", "browser": browser or "",
        "smart": bool(smart), "pick": pick or "",
        "status": "queued", "percent": 0, "speed": "", "eta": "",
        "title": "", "filename": "", "error": "", "created": time.time(),
        "started": 0, "finished": 0, "size": 0, "log": [],
    }
    job_log(job, "Masuk antrean" + (" (mode Smart / tembus iklan)" if smart else ""))
    with jobs_lock:
        jobs[jid] = job
    threading.Thread(target=run_job, args=(jid,), daemon=True).start()
    return job

# ---------- unduh & konversi ----------
def download_into(job, target_url, headers, tmpdir):
    """Download target_url ke tmpdir dengan yt-dlp. Return (filepath, info)."""
    def hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            job["percent"] = round(done * 100 / total, 1) if total else 0
            job["speed"] = (d.get("_speed_str") or "").strip()
            job["eta"] = (d.get("_eta_str") or "").strip()
        elif d["status"] == "finished":
            job["status"] = "processing"
            job["percent"] = 100
            job_log(job, "Download selesai, memproses...")
    opts = {
        "outtmpl": os.path.join(tmpdir, "%(title).80s [%(id)s].%(ext)s"),
        "progress_hooks": [hook],
        "noplaylist": True,
        "retries": 5,
        "fragment_retries": 10,
        "concurrent_fragment_downloads": 8,
        "quiet": True,
        "no_warnings": True,
    }
    if FFMPEG:
        opts["ffmpeg_location"] = FFMPEG
    if headers:
        opts["http_headers"] = headers
    if job["browser"]:
        opts["cookiesfrombrowser"] = (job["browser"],)
    if job["audio"]:
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]
    else:
        opts["format"] = QUALITY_FORMATS.get(job["quality"], QUALITY_FORMATS["best"])
        opts["format_sort"] = ["res", "fps", "vcodec:h264", "br", "size"]
        opts["merge_output_format"] = "mp4"
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(target_url, download=True)
    files = [os.path.join(tmpdir, f) for f in os.listdir(tmpdir)
             if os.path.isfile(os.path.join(tmpdir, f)) and not f.endswith((".part", ".ytdl"))]
    if not files:
        raise RuntimeError("Tidak ada file hasil unduhan")
    files.sort(key=lambda p: os.path.getmtime(p))
    return files[-1], info or {}

def ensure_mp4(job, path):
    """Paksa hasil jadi .mp4: remux tanpa rugi; gagal -> encode ulang H.264/AAC."""
    if not FFMPEG or job["audio"]:
        return path
    if path.lower().endswith(".mp4"):
        return path
    job["status"] = "processing"
    out = os.path.splitext(path)[0] + ".mp4"
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    r = subprocess.run([FFMPEG, "-y", "-i", path, "-map", "0:v?", "-map", "0:a?",
                        "-c", "copy", "-movflags", "+faststart", out],
                       capture_output=True, text=True, timeout=1800, **kw)
    if r.returncode != 0 or not os.path.isfile(out):
        job_log(job, "Remux gagal, encode ulang ke H.264/AAC...")
        r = subprocess.run([FFMPEG, "-y", "-i", path, "-map", "0:v?", "-map", "0:a?",
                            "-c:v", "libx264", "-preset", "medium", "-crf", "16",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                            "-movflags", "+faststart", out],
                           capture_output=True, text=True, timeout=3600, **kw)
    if r.returncode == 0 and os.path.isfile(out):
        os.remove(path)
        job_log(job, "Dikonversi ke .mp4")
        return out
    job_log(job, "Konversi ke mp4 gagal; file asli dipertahankan")
    return path

def fingerprint(path):
    size = os.path.getsize(path)
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for off in (0, max(0, size // 2 - 262144), max(0, size - 524288)):
            f.seek(off)
            h.update(f.read(524288))
    return f"{size}:{h.hexdigest()}"

def find_duplicate(path):
    fp = fingerprint(path)
    for name in os.listdir(DOWNLOADS):
        p = os.path.join(DOWNLOADS, name)
        if os.path.isfile(p) and os.path.abspath(p) != os.path.abspath(path):
            try:
                if fingerprint(p) == fp:
                    return name
            except Exception:
                pass
    return None

def finalize(job, path, info):
    path = ensure_mp4(job, path)
    job["title"] = info.get("title") or job["title"]
    dup = find_duplicate(path)
    if dup:
        os.remove(path)
        job["status"] = "duplicate"
        job["filename"] = dup
        job["size"] = os.path.getsize(os.path.join(DOWNLOADS, dup))
        job_log(job, f"File kembar terdeteksi — sudah ada: {dup}. Salinan dibuang.")
        return
    name = os.path.basename(path)
    dest = os.path.join(DOWNLOADS, name)
    if os.path.abspath(dest) != os.path.abspath(path):
        if os.path.exists(dest):
            stem, ext = os.path.splitext(name)
            n = 2
            while os.path.exists(os.path.join(DOWNLOADS, f"{stem}_{n}{ext}")):
                n += 1
            name = f"{stem}_{n}{ext}"
            dest = os.path.join(DOWNLOADS, name)
        shutil.move(path, dest)
    job["filename"] = name
    job["size"] = os.path.getsize(dest)
    job["status"] = "done"
    h = ""
    fmts = info.get("formats") or []
    heights = [f.get("height") for f in fmts if f.get("height")]
    if heights:
        h = f"{max(heights)}p "
    job_log(job, f"Selesai: {name} ({h}{job['size']/1048576:.1f} MB)")

def run_job(jid):
    with jobs_lock:
        job = jobs[jid]
    tmpdir = os.path.join(DOWNLOADS, f"_tmp_{jid}")
    try:
        with slots:
            job["status"] = "downloading"
            job["started"] = time.time()
            os.makedirs(tmpdir, exist_ok=True)
            base_headers = {"User-Agent": sniffer.UA if sniffer else "Mozilla/5.0"}
            if job["referer"]:
                base_headers["Referer"] = job["referer"]

            if TERABOX_OK and not job["stream"] and terabox.is_terabox(job["url"]):
                job_log(job, "Link Terabox terdeteksi — memakai API Terabox (yt-dlp tidak mendukung Terabox)")
                client = terabox.TeraClient(load_terabox_cookie(), log=lambda m: job_log(job, m))
                try:
                    videos = client.list_videos(job["url"])
                except terabox.TeraboxError as e:
                    job["status"] = "error"
                    job["error"] = str(e)
                    job_log(job, f"Gagal: {str(e)[:200]}")
                    return
                if not videos:
                    job["status"] = "error"
                    job["error"] = "Tidak ada file video di link Terabox ini."
                    job_log(job, "Gagal: tidak ada file video")
                    return
                if job["audio"]:
                    videos = videos[:1]
                job_log(job, f"Terabox: {len(videos)} file video ditemukan")
                total_all = sum(v["size"] for v in videos) or 1
                done_bytes = 0
                results = []
                for idx, v in enumerate(videos, 1):
                    job_log(job, f"Terabox {idx}/{len(videos)}: {v['name']} ({v['size'] / 1048576:.1f} MB)")
                    dest = os.path.join(tmpdir, os.path.basename(v["name"]) or "video.mp4")
                    base_done = done_bytes
                    def prog(d, t, _b=base_done):
                        job["percent"] = round(min(99.0, (_b + d) / total_all * 100), 1)
                    client.download(v, dest, progress=prog)
                    done_bytes += v["size"]
                    if job["audio"] and FFMPEG:
                        mp3 = os.path.splitext(dest)[0] + ".mp3"
                        r = subprocess.run([FFMPEG, "-y", "-i", dest, "-vn", "-c:a", "libmp3lame", "-b:a", "192k", mp3],
                                           capture_output=True, text=True, timeout=1800)
                        if r.returncode == 0 and os.path.isfile(mp3):
                            os.remove(dest)
                            dest = mp3
                    finalize(job, dest, {"title": os.path.splitext(v["name"])[0]})
                    results.append((job["filename"], job["size"]))
                job["status"] = "done"
                job["percent"] = 100.0
                job["filename"] = results[0][0]
                job["size"] = sum(s for _, s in results)
                if len(results) > 1:
                    job_log(job, f"Terabox selesai: {len(results)} file — " + ", ".join(n for n, _ in results))
                return

            candidates = []
            sniffed = False
            if job["stream"]:
                candidates = [{"url": job["stream"], "kind": "playlist", "headers": {}, "rank_kind": "playlist"}]
                job_log(job, "Stream manual dipakai")
            elif job["pick"] and SNIFFER_OK:
                job_log(job, f"Mode pick: klik nama file '{job['pick']}' di halaman...")
                candidates = sniffer.sniff_pick(job["url"], job["pick"], log=lambda m: job_log(job, m))
                sniffed = True
            elif job["smart"] and SNIFFER_OK:
                job_log(job, "Mode Smart: sniffer jalan dulu...")
                candidates = sniffer.sniff(job["url"], smart=True, log=lambda m: job_log(job, m))
                sniffed = True

            if not candidates and not job["stream"] and not job["pick"]:
                try:
                    job_log(job, "Mencoba yt-dlp langsung...")
                    path, info = download_into(job, job["url"], base_headers, tmpdir)
                    finalize(job, path, info)
                    return
                except Exception as e:
                    job_log(job, f"yt-dlp langsung gagal: {clean_msg(e)[:150]}")
                    job["status"] = "downloading"
                    job["percent"] = 0
                    if SNIFFER_OK and not sniffed:
                        job_log(job, "Beralih ke sniffer browser...")
                        candidates = sniffer.sniff(job["url"], smart=job["smart"], log=lambda m: job_log(job, m))

            if not candidates:
                extra = "" if SNIFFER_OK else " (Sniffer belum terpasang: jalankan install-sniffer)"
                job["status"] = "error"
                if job["pick"]:
                    job["error"] = f"File '{job['pick']}' tidak tertangkap lewat klik nama di halaman itu." + extra
                else:
                    job["error"] = "Stream tidak tertangkap otomatis. Coba isi Link stream (master.m3u8) manual di Pengaturan lanjutan." + extra
                job_log(job, "Gagal: tidak ada kandidat stream")
                return

            candidates = sniffer.rank_candidates(candidates, smart=job["smart"]) if sniffer else candidates
            for i, c in enumerate(candidates):
                desc = []
                if c.get("height"):
                    desc.append(f"{c['height']}p" if c["height"] < 5000 else "master")
                if c.get("duration"):
                    desc.append(f"{int(c['duration'])} dtk")
                job_log(job, f"Kandidat {i+1}/{len(candidates)} [{c['kind']}] {' '.join(desc)} {c['url'][:90]}")
                headers = {**base_headers, **(c.get("headers") or {})}
                if job["referer"]:
                    headers["Referer"] = job["referer"]
                if c["kind"] == "playlist" and sniffer and sniffer.has_drm(c["url"], headers):
                    job_log(job, "Kandidat ber-DRM — dilewati (Mbegal tidak melewati DRM)")
                    job["error"] = "Stream ber-DRM terdeteksi; tidak bisa diunduh."
                    continue
                try:
                    path, info = download_into(job, c["url"], headers, tmpdir)
                except Exception as e:
                    job_log(job, f"Kandidat gagal: {clean_msg(e)[:150]}")
                    job["status"] = "downloading"
                    job["percent"] = 0
                    job["error"] = clean_msg(e)
                    continue
                dur = info.get("duration")
                if job["smart"] and i < len(candidates) - 1 and dur and dur < 45:
                    job_log(job, f"Hasil hanya {int(dur)} dtk — dibuang (kemungkinan iklan)")
                    try:
                        os.remove(path)
                    except Exception:
                        pass
                    job["status"] = "downloading"
                    continue
                finalize(job, path, info)
                return
            if job["status"] != "duplicate":
                job["status"] = "error"
                if not job["error"]:
                    job["error"] = "Semua kandidat stream gagal diunduh."
                job_log(job, f"Gagal: {job['error'][:200]}")
    except Exception as e:
        job["status"] = "error"
        job["error"] = clean_msg(e)
        job_log(job, f"Gagal: {job['error'][:200]}")
    finally:
        job["finished"] = time.time()
        shutil.rmtree(tmpdir, ignore_errors=True)

# ---------- files ----------
def list_files():
    out = []
    for f in sorted(os.listdir(DOWNLOADS)):
        p = os.path.join(DOWNLOADS, f)
        if os.path.isfile(p) and not f.endswith(".part"):
            st = os.stat(p)
            out.append({"name": f, "size": st.st_size, "mtime": st.st_mtime})
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out

def safe_path(name):
    name = os.path.basename(unquote(name))
    p = os.path.join(DOWNLOADS, name)
    return p if os.path.dirname(os.path.abspath(p)) == DOWNLOADS and os.path.isfile(p) else None

# ---------- notes ----------
def read_notes():
    try:
        with open(NOTES_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d.get("text", ""), int(d.get("rev", 0))
    except Exception:
        return "", 0

def write_notes(text):
    text = (text or "")[:200_000]
    with notes_lock:
        _, rev = read_notes()
        rev += 1
        tmp = NOTES_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"text": text, "rev": rev}, f)
        os.replace(tmp, NOTES_FILE)
        return rev

# ---------- scan ----------
FILE_LINK_RE = re.compile(r'(?:href|src)\s*=\s*"([^"]+?\.(?:mp4|webm|mkv|mov|m4v|m3u8|mpd)(?:\?[^"]*)?)"', re.I)
UA_BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"

def head_size(url):
    try:
        req = Request(url, method="HEAD", headers={"User-Agent": UA_BROWSER})
        with urlopen(req, timeout=8) as r:
            ct = r.headers.get("Content-Type", "")
            if ct.startswith(("video/", "application/octet-stream", "application/vnd.apple", "application/dash")):
                return int(r.headers.get("Content-Length") or 0)
    except Exception:
        pass
    return 0

def scan_page(url):
    items, seen = [], set()
    if YTDLP_OK:
        try:
            with YoutubeDL({"quiet": True, "extract_flat": "in_playlist", "no_warnings": True}) as ydl:
                info = ydl.extract_info(url, download=False)
            entries = info.get("entries") if info else None
            if entries and len(entries) >= 2:
                for e in entries:
                    if not e:
                        continue
                    u = e.get("url") or e.get("webpage_url") or ""
                    if u and u not in seen:
                        seen.add(u)
                        items.append({"name": e.get("title") or u, "url": u, "size": 0, "kind": "page"})
                if items:
                    return items
        except Exception:
            pass
    try:
        req = Request(url, headers={"User-Agent": UA_BROWSER})
        with urlopen(req, timeout=15) as r:
            html = r.read(2_000_000).decode("utf-8", errors="ignore")
    except Exception as e:
        raise RuntimeError(f"Gagal membuka halaman: {str(e)[:150]}")
    for m in FILE_LINK_RE.finditer(html):
        u = urljoin(url, m.group(1))
        if u not in seen:
            seen.add(u)
            name = unquote(urlparse(u).path.rsplit("/", 1)[-1]) or u
            items.append({"name": name, "url": u, "size": 0, "kind": "file"})
    return items

def fill_sizes(items):
    targets = [i for i in items if i["kind"] == "file" and not i.get("size")][:20]
    if targets:
        with ThreadPoolExecutor(4) as ex:
            for it, sz in zip(targets, ex.map(head_size, [i["url"] for i in targets])):
                it["size"] = sz
    return items

# ---------- security ----------
def host_allowed(host_header):
    if not host_header:
        return False
    host = host_header.strip().lower()
    if host.startswith("["):
        host = host[1:].split("]")[0]
    else:
        host = host.split(":")[0]
    if host == "localhost" or host.endswith(".local") or host.endswith(".ts.net"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private or ip.is_link_local
    except ValueError:
        return False

def check_auth(handler):
    if not PASSWORD:
        return True
    hdr = handler.headers.get("Authorization", "")
    if hdr.startswith("Basic "):
        try:
            dec = base64.b64decode(hdr[6:]).decode("utf-8", errors="ignore")
            _, _, pw = dec.partition(":")
            return hmac.compare_digest(pw, PASSWORD)
        except Exception:
            return False
    return False

class FastServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def setup(self):
        super().setup()
        try:
            import socket as _s
            self.connection.setsockopt(_s.IPPROTO_TCP, _s.TCP_NODELAY, 1)
        except Exception:
            pass

    def guard(self):
        if not host_allowed(self.headers.get("Host", "")):
            self.send_error(403, "Host tidak diizinkan")
            return False
        if not check_auth(self):
            body = b"Login diperlukan"
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="Mbegal"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except Exception:
                pass
            return False
        return True

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return None
        ln = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(ln) or b"{}")
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def do_GET(self):
        if not self.guard():
            return
        path = urlparse(self.path).path
        if path == "/api/jobs":
            with jobs_lock:
                data = sorted(jobs.values(), key=lambda j: j["created"], reverse=True)[:50]
            return self.send_json({"jobs": data, "ytdlp": YTDLP_OK, "sniffer": SNIFFER_OK,
                                   "auth": bool(PASSWORD), "max_parallel": MAX_PARALLEL,
                                   "terabox_cookie": bool(load_terabox_cookie())})
        if path == "/api/files":
            return self.send_json({"files": list_files()})
        if path == "/api/notes":
            text, rev = read_notes()
            return self.send_json({"text": text, "rev": rev})
        if path.startswith("/files/"):
            return self.serve_download(path[len("/files/"):])
        name = "index.html" if path == "/" else path.lstrip("/")
        if PUBLIC:
            fp = os.path.join(PUBLIC, name)
            if os.path.isfile(fp) and os.path.dirname(os.path.abspath(fp)) == PUBLIC:
                return self.serve_file(fp)
        elif ZIP_STATIC is not None:
            try:
                data = ZIP_STATIC.read("public/" + name)
                self.send_response(200)
                self.send_header("Content-Type", mimetypes.guess_type(name)[0] or "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            except KeyError:
                pass
        self.send_error(404)

    def do_HEAD(self):
        if not self.guard():
            return
        path = urlparse(self.path).path
        if path.startswith("/files/"):
            p = safe_path(path[len("/files/"):])
            if not p:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(p)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(os.path.getsize(p)))
            self.send_header("Accept-Ranges", "bytes")
            qs = parse_qs(urlparse(self.path).query)
            if "dl" in qs:
                self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(p)}"')
            self.end_headers()
            return
        self.send_error(404)

    def do_POST(self):
        if not self.guard():
            return
        path = urlparse(self.path).path
        data = self.read_json()
        if data is None:
            return self.send_json({"error": "Body wajib JSON (Content-Type: application/json)"}, 400)
        if path == "/api/notes":
            rev = write_notes(data.get("text", ""))
            return self.send_json({"rev": rev})
        if path == "/api/terabox-cookie":
            save_terabox_cookie(data.get("cookie", ""))
            return self.send_json({"ok": True, "set": bool(load_terabox_cookie())})
        if path == "/api/scan":
            url = (data.get("url") or "").strip()
            if not url:
                return self.send_json({"error": "URL kosong"}, 400)
            try:
                items = scan_page(url)
                if data.get("browser") and SNIFFER_OK:
                    extra = sniffer.scan_browser(url)
                    have_names = {i["name"] for i in items}
                    have_urls = {i["url"] for i in items if i.get("url")}
                    for it in extra:
                        if it["name"] not in have_names and (not it.get("url") or it["url"] not in have_urls):
                            items.append(it)
                for it in items:
                    it.setdefault("thumb", "")
                    it.setdefault("pick", "")
                return self.send_json({"items": fill_sizes(items)})
            except Exception as e:
                return self.send_json({"error": clean_msg(e)}, 400)
        if not YTDLP_OK:
            return self.send_json({"error": "yt-dlp belum terinstall. Jalankan ./install.sh dulu."}, 500)
        if path == "/api/info":
            url = (data.get("url") or "").strip()
            if not url:
                return self.send_json({"error": "URL kosong"}, 400)
            try:
                with YoutubeDL({"quiet": True, "noplaylist": True}) as ydl:
                    info = ydl.extract_info(url, download=False)
                heights = sorted({f["height"] for f in info.get("formats", []) if f.get("height")}, reverse=True)
                return self.send_json({
                    "title": info.get("title"), "duration": info.get("duration"),
                    "uploader": info.get("uploader"), "thumbnail": info.get("thumbnail"),
                    "source": info.get("extractor_key"), "heights": heights,
                    "webpage": info.get("webpage_url"),
                })
            except Exception as e:
                msg = clean_msg(e)
                hint = ""
                if "Sign in to confirm" in msg or "bot" in msg.lower():
                    hint = "YouTube dari IP ini kena bot-check. Coba dari jaringan rumah/HP, atau pakai versi CLI dengan --cookies."
                elif "login" in msg.lower() or "cookies" in msg.lower():
                    hint = "Situs ini butuh login. Pakai versi CLI dengan --cookies cookies.txt."
                return self.send_json({"error": msg, "hint": hint}, 400)
        if path == "/api/download":
            stream = (data.get("stream") or "").strip()
            urls = data.get("urls") or ([data.get("url")] if data.get("url") else [])
            urls = [u.strip() for u in urls if u and u.strip()]
            items = data.get("items") or []
            if not urls and not stream and not items:
                return self.send_json({"error": "URL kosong"}, 400)
            kw = dict(quality=data.get("quality", "best"), audio=data.get("audio", False),
                      referer=data.get("referer", ""), browser=data.get("browser", ""),
                      smart=data.get("smart", False))
            created = []
            page_url = (data.get("page") or (urls[0] if urls else "")).strip()
            for it in items:
                iu = (it.get("url") or "").strip()
                ipick = (it.get("pick") or "").strip()
                iname = (it.get("name") or "").strip()
                if iu:
                    created.append(new_job(iu, **kw))
                elif ipick or iname:
                    created.append(new_job(page_url, pick=ipick or iname, **kw))
            if stream:
                created.append(new_job(urls[0] if urls else stream, stream=stream, **kw))
            elif not items:
                for u in urls:
                    created.append(new_job(u, **kw))
            return self.send_json({"jobs": created})
        if path == "/api/delete":
            p = safe_path(data.get("name", ""))
            if p:
                os.remove(p)
                return self.send_json({"ok": True})
            return self.send_json({"error": "File tidak ditemukan"}, 404)
        if path == "/api/jobs/clear":
            with jobs_lock:
                done_ids = [j["id"] for j in jobs.values() if j["status"] in ("done", "duplicate") or (data.get("errors") and j["status"] == "error")]
                for jid in done_ids:
                    del jobs[jid]
            return self.send_json({"ok": True, "cleared": len(done_ids)})
        self.send_error(404)

    def serve_file(self, fp, as_attachment=False):
        size = os.path.getsize(fp)
        ctype = mimetypes.guess_type(fp)[0] or "application/octet-stream"
        start, end, status = 0, size - 1, 200
        range_hdr = self.headers.get("Range")
        if range_hdr and range_hdr.startswith("bytes="):
            try:
                s, e = range_hdr[6:].split("-", 1)
                start = int(s) if s else 0
                end = int(e) if e else size - 1
                status = 206
            except Exception:
                start, end, status = 0, size - 1, 200
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if as_attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(fp)}"')
        self.end_headers()
        length = end - start + 1
        # Jalur cepat: os.sendfile (kernel, tanpa salin ke userspace) bila ada
        if hasattr(os, "sendfile"):
            try:
                self.wfile.flush()
                out_fd = self.connection.fileno()
                with open(fp, "rb") as f:
                    in_fd = f.fileno()
                    remaining, offset = length, start
                    while remaining > 0:
                        sent = os.sendfile(out_fd, in_fd, offset, min(remaining, 1024 * 1024))
                        if sent == 0:
                            break
                        offset += sent
                        remaining -= sent
                return
            except (OSError, AttributeError):
                pass
        with open(fp, "rb") as f:
            f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = f.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break
                remaining -= len(chunk)

    def serve_download(self, name):
        p = safe_path(name)
        if not p:
            return self.send_error(404)
        qs = parse_qs(urlparse(self.path).query)
        self.serve_file(p, as_attachment="dl" in qs)

if __name__ == "__main__":
    if not YTDLP_OK:
        print("⚠ yt-dlp belum terinstall — jalankan ./install.sh dulu.")
    print(f"Sniffer (Playwright/Chromium): {'AKTIF' if SNIFFER_OK else 'nonaktif — jalankan install-sniffer untuk menangkap stream dari halaman web'}")
    if PASSWORD:
        print("🔒 Password AKTIF (Basic Auth).")
    else:
        print("⚠ Tanpa password — aktifkan lewat password.txt bila dibuka ke perangkat lain.")
    print(f"Mbegal Web v3 di http://localhost:{PORT}  (maks {MAX_PARALLEL} paralel, hasil: {DOWNLOADS})")
    # Buka browser otomatis hanya untuk mode lokal (diaktifkan oleh start-web
    # lewat VDL_OPEN_BROWSER=1). Server/systemd TIDAK menyetelnya, jadi headless aman.
    if os.environ.get("VDL_OPEN_BROWSER") == "1":
        _open_url = f"http://localhost:{PORT}"
        def _open_browser():
            try:
                import webbrowser
                webbrowser.open(_open_url)
            except Exception:
                pass
        threading.Timer(1.5, _open_browser).start()
    FastServer((HOST, PORT), Handler).serve_forever()
