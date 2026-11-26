# -*- coding: utf-8 -*-
"""
Dukungan Terabox untuk Mbegal — unduh video dari link berbagi Terabox
(terabox.com dan domain cerminnya) lewat API web resmi Terabox.

yt-dlp TIDAK punya extractor Terabox, jadi modul ini bicara langsung ke
API: shorturlinfo -> daftar file (termasuk isi folder, rekursif) -> dlink.

PENTING: API Terabox menolak permintaan tanpa sesi login (errno 400210
"need verify"). Karena itu unduhan Terabox butuh COOKIE akun Terabox
(konten cookie dari browser yang sudah login, minimal nilai `ndus=...`).
Cookie diberikan lewat UI (Pengaturan lanjutan), file terabox-cookie.txt,
atau variabel lingkungan TERABOX_COOKIE. Cookie tidak pernah dicatat ke log.

Kecepatan unduh dari dlink dibatasi oleh Terabox sendiri (terutama akun
gratis) — itu kebijakan server mereka, bukan batas Mbegal.
"""
import json
import os
import re
import urllib.request
import urllib.parse
import urllib.error
import http.cookiejar

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")
API = "https://www.terabox.com/api"
APP_PARAMS = "app_id=250528&web=1&channel=chunlei&clienttype=0"

HOST_RE = re.compile(
    r"(^|\.)(terabox\.com|teraboxapp\.com|terabox\.fun|1024terabox\.com|"
    r"1024tera\.com|mirrobox\.com|nephobox\.com|freemb\.com|momerybox\.com|"
    r"gibox\.com|dubox\.com)$", re.I)
VIDEO_EXTS = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv",
              ".m4v", ".ts", ".rmvb", ".3gp")

ERRNO_MSG = {
    400210: "Terabox meminta verifikasi sesi. Isi Cookie Terabox (akun yang sudah login) di Pengaturan lanjutan, lalu coba lagi.",
    -6: "Cookie Terabox tidak valid / sesi berakhir. Ambil cookie baru dari browser yang login Terabox.",
    113: "Link ini butuh login. Isi Cookie Terabox di Pengaturan lanjutan.",
    105: "Link berbagi tidak valid atau sudah dihapus pemiliknya.",
    -9: "File tidak ditemukan — link mungkin sudah kedaluwarsa atau dihapus.",
    2: "File tidak ditemukan — link mungkin sudah kedaluwarsa atau dihapus.",
    103: "Link ini dilindungi kata sandi. Tambahkan &pwd=KATA_SANDI di akhir link berbaginya.",
    -21: "Link ini dilindungi kata sandi. Tambahkan &pwd=KATA_SANDI di akhir link berbaginya.",
}


class TeraboxError(Exception):
    pass


def is_terabox(url):
    try:
        host = urllib.parse.urlparse(url).hostname or ""
    except Exception:
        return False
    return bool(HOST_RE.search(host)) and ("/s/" in url or "surl=" in url)


def parse_surl(url):
    """Ambil kode surl + pwd opsional dari link berbagi."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    pwd = (q.get("pwd") or [""])[0]
    m = re.search(r"[?&]surl=([\w\-]+)", url)
    if m:
        surl = m.group(1)
    else:
        m = re.search(r"/s/([\w\-]+)", url)
        surl = m.group(1) if m else ""
    return surl, pwd


class TeraClient:
    def __init__(self, cookie="", log=lambda m: None):
        self.cookie = (cookie or "").strip()
        self.log = log
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))
        self._warmed = False

    def _headers(self, referer="https://www.terabox.com/"):
        h = {"User-Agent": UA, "Referer": referer,
             "Accept": "application/json, text/plain, */*"}
        if self.cookie:
            h["Cookie"] = self.cookie
        return h

    def _get_json(self, url, referer="https://www.terabox.com/"):
        req = urllib.request.Request(url, headers=self._headers(referer))
        try:
            with self.opener.open(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raise TeraboxError(f"Server Terabox membalas HTTP {e.code}")
        except Exception as e:
            raise TeraboxError(f"Tidak bisa menghubungi Terabox: {str(e)[:140]}")

    def _warmup(self, surl):
        """Kunjungi halaman berbagi sekali agar cookie sesi (csrf dll) terbentuk."""
        if self._warmed:
            return
        self._warmed = True
        try:
            req = urllib.request.Request(
                f"https://www.terabox.com/s/{surl}", headers=self._headers())
            self.opener.open(req, timeout=20).read(1024)
        except Exception:
            pass

    def _check(self, data):
        errno = data.get("errno", 0)
        if errno != 0:
            msg = ERRNO_MSG.get(errno) or f"Terabox membalas error {errno}: {data.get('errmsg', '')}"
            raise TeraboxError(msg)
        return data

    def list_videos(self, share_url):
        """Kembalikan daftar file video dari link berbagi (folder dijelajahi rekursif).
        Item: {name, size, dlink, path}."""
        surl, pwd = parse_surl(share_url)
        if not surl:
            raise TeraboxError("Kode link berbagi (surl) tidak ditemukan di URL.")
        if not self.cookie:
            self.log("Terabox: cookie kosong — sebagian besar link akan ditolak Terabox (errno verifikasi).")
        self._warmup(surl)
        q = f"{APP_PARAMS}&shorturl={urllib.parse.quote(surl)}&root=1"
        if pwd:
            q += f"&pwd={urllib.parse.quote(pwd)}"
        data = self._check(self._get_json(f"{API}/shorturlinfo?{q}"))
        items = data.get("list") or []
        share_name = (data.get("shareid") and "") or ""
        self.log(f"Terabox: {len(items)} entri di folder utama")
        videos = []
        for it in items:
            self._collect(it, surl, pwd, videos, depth=0)
        return videos

    def _collect(self, it, surl, pwd, videos, depth):
        if it.get("isdir"):
            if depth >= 5:
                return
            path = it.get("path") or ""
            self.log(f"Terabox: membuka folder {it.get('server_filename') or path}")
            sub = self._list_dir(surl, pwd, path)
            for s in sub:
                self._collect(s, surl, pwd, videos, depth + 1)
            return
        name = it.get("server_filename") or it.get("filename") or "video"
        is_video = str(it.get("category")) == "1" or name.lower().endswith(VIDEO_EXTS)
        if is_video and it.get("dlink"):
            videos.append({
                "name": name,
                "size": int(it.get("size") or 0),
                "dlink": it["dlink"],
                "path": it.get("path") or name,
            })

    def _list_dir(self, surl, pwd, dir_path):
        q = (f"{APP_PARAMS}&shorturl={urllib.parse.quote(surl)}"
             f"&dir={urllib.parse.quote(dir_path)}&num=1000&page=1&order=name&desc=0")
        if pwd:
            q += f"&pwd={urllib.parse.quote(pwd)}"
        try:
            data = self._check(self._get_json(f"{API}/list?{q}"))
            return data.get("list") or []
        except TeraboxError as e:
            self.log(f"Terabox: isi folder {dir_path} tidak terbaca ({e}) — dilewati")
            return []

    def download(self, item, dest_path, progress=None):
        """Unduh dlink ke dest_path. progress(downloaded, total) opsional."""
        req = urllib.request.Request(item["dlink"], headers=self._headers())
        try:
            resp = self.opener.open(req, timeout=60)
        except urllib.error.HTTPError as e:
            raise TeraboxError(f"Unduhan ditolak Terabox (HTTP {e.code}) — dlink mungkin kedaluwarsa, ulangi job-nya.")
        except Exception as e:
            raise TeraboxError(f"Tidak bisa mulai unduhan: {str(e)[:140]}")
        ct = (resp.headers.get("Content-Type") or "").lower()
        total = int(resp.headers.get("Content-Length") or item.get("size") or 0)
        if "text/html" in ct and total and total < 100_000:
            body = resp.read().decode("utf-8", "replace")
            if "errno" in body:
                raise TeraboxError("Terabox menolak dlink (sesi/cookie tidak diterima). Perbarui Cookie Terabox.")
            raise TeraboxError("Terabox membalas halaman HTML, bukan file video — dlink tidak valid.")
        done = 0
        with open(dest_path, "wb") as f:
            while True:
                chunk = resp.read(262144)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total or done)
        if total and done < total * 0.98:
            raise TeraboxError(f"Unduhan terputus di tengah ({done}/{total} byte)")
        return done
