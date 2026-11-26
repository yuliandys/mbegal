#!/usr/bin/env python3
"""
Mbegal - Video Downloader
Download video dari link apapun yang didukung yt-dlp (1000+ situs):
YouTube, TikTok, Instagram, Facebook, X/Twitter, Vimeo, Dailymotion, dll.
Juga mendukung link file langsung (.mp4/.webm/.mkv/.mov/.mp3).

Pakai:
  python3 mbegal.py <url>
  python3 mbegal.py <url> -q 720
  python3 mbegal.py <url> --audio
  python3 mbegal.py --info <url>
  python3 mbegal.py --batch list.txt
"""
import argparse
import os
import sys

try:
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError
except ImportError:
    print("ERROR: yt-dlp belum terinstall.")
    print("Jalankan dulu: ./install.sh   (atau: pip install yt-dlp)")
    sys.exit(1)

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

def progress_hook(d):
    if d["status"] == "downloading":
        pct = d.get("_percent_str", "").strip()
        speed = d.get("_speed_str", "").strip()
        eta = d.get("_eta_str", "").strip()
        name = os.path.basename(d.get("filename", ""))
        print(f"\r  ⬇ {name[:40]:40} {pct}  {speed}  ETA {eta}   ", end="", flush=True)
    elif d["status"] == "finished":
        print(f"\n  ✔ Selesai download: {os.path.basename(d.get('filename',''))}")
        print("    Memproses / menggabungkan file (ffmpeg)...")

def build_opts(args):
    out_dir = os.path.abspath(args.output)
    os.makedirs(out_dir, exist_ok=True)
    opts = {
        "outtmpl": os.path.join(out_dir, "%(title).80s [%(id)s].%(ext)s"),
        "progress_hooks": [progress_hook],
        "noplaylist": not args.playlist,
        "retries": 5,
        "fragment_retries": 5,
        "concurrent_fragment_downloads": 4,
    }
    if args.audio:
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }]
    else:
        opts["format"] = QUALITY_FORMATS.get(args.quality, QUALITY_FORMATS["best"])
        # Gabung jadi mp4 kalau memungkinkan agar gampang diputar di mana saja
        opts["merge_output_format"] = "mp4"
    if args.cookies:
        opts["cookiefile"] = args.cookies
    return opts

def show_info(url):
    try:
        import terabox as _tb
        if _tb.is_terabox(url):
            cookie = os.environ.get("TERABOX_COOKIE", "").strip()
            client = _tb.TeraClient(cookie)
            vids = client.list_videos(url)
            print(f"Terabox: {len(vids)} file video")
            for v in vids:
                print(f"  {v['name']}  ({v['size'] / 1048576:.1f} MB)")
            return None
    except Exception as e:
        print(f"❌ GAGAL info Terabox: {str(e)[:200]}")
        return None
    try:
        with YoutubeDL({"quiet": True, "noplaylist": True}) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:
        print(f"❌ Gagal ambil info: {str(e)[:300]}")
        print("Tips: YouTube dari IP datacenter/VPS sering kena bot-check.")
        print("      Di HP/PC jaringan rumah biasanya langsung jalan, atau pakai --cookies cookies.txt")
        sys.exit(1)
    print(f"Judul   : {info.get('title')}")
    print(f"Sumber  : {info.get('extractor_key')} / {info.get('webpage_url_domain')}")
    dur = info.get("duration") or 0
    print(f"Durasi  : {dur//60}:{dur%60:02d}")
    print(f"Uploader: {info.get('uploader')}")
    print("\nFormat yang tersedia (terbaik di bawah):")
    fmts = [f for f in info.get("formats", []) if f.get("vcodec") not in (None, "none")]
    for f in fmts[-12:]:
        h = f.get("height") or "-"
        size = f.get("filesize") or f.get("filesize_approx") or 0
        size_mb = f"{size/1048576:.1f} MB" if size else "?"
        print(f"  {str(h):>5}p  {f.get('ext',''):5}  {size_mb:>10}  {f.get('format_note','')}")
    return info

def download_terabox(url, args):
    """Link Terabox tidak didukung yt-dlp — pakai modul terabox (API resmi)."""
    import terabox
    cookie = os.environ.get("TERABOX_COOKIE", "").strip()
    if not cookie:
        cf = os.path.join(os.path.dirname(os.path.abspath(__file__)), "terabox-cookie.txt")
        if os.path.isfile(cf):
            with open(cf, encoding="utf-8") as f:
                cookie = f.read().strip()
    client = terabox.TeraClient(cookie, log=lambda m: print(f"  {m}"))
    videos = client.list_videos(url)
    if not videos:
        print("  ❌ Tidak ada file video di link Terabox ini")
        return False
    out_dir = os.path.abspath(args.output)
    os.makedirs(out_dir, exist_ok=True)
    ok = True
    for i, v in enumerate(videos, 1):
        dest = os.path.join(out_dir, os.path.basename(v["name"]) or "video.mp4")
        print(f"  ⬇ [{i}/{len(videos)}] {v['name']} ({v['size'] / 1048576:.1f} MB)")
        last = [-1]
        def prog(d, t):
            pct = int(d * 100 / t) if t else 0
            if pct // 10 != last[0] // 10:
                last[0] = pct
                print(f"     {pct}%", end="\r", flush=True)
        try:
            client.download(v, dest, progress=prog)
            print(f"  ✅ BERHASIL: {os.path.basename(dest)}")
        except Exception as e:
            ok = False
            print(f"  ❌ GAGAL: {str(e)[:200]}")
    return ok

def download_one(url, args):
    print(f"\n▶ {url}")
    try:
        import terabox as _tb
        if _tb.is_terabox(url):
            return download_terabox(url, args)
    except Exception as e:
        print(f"  ❌ GAGAL (Terabox): {str(e)[:300]}")
        print("     Tips: Terabox butuh cookie akun. Isi file terabox-cookie.txt di folder Mbegal")
        print("           atau set env TERABOX_COOKIE (dari browser yang login terabox.com).")
        return False
    try:
        with YoutubeDL(build_opts(args)) as ydl:
            info = ydl.extract_info(url, download=True)
            title = info.get("title", url) if info else url
        print(f"  ✅ BERHASIL: {title}")
        return True
    except DownloadError as e:
        print(f"  ❌ GAGAL: {str(e)[:300]}")
        print("     Tips: video private/umur-terbatas butuh cookies. Pakai: --cookies cookies.txt")
        print("           (export cookies dari browser pakai ekstensi 'Get cookies.txt LOCALLY')")
        return False
    except Exception as e:
        print(f"  ❌ GAGAL: {type(e).__name__}: {str(e)[:300]}")
        return False

def main():
    p = argparse.ArgumentParser(prog="mbegal", description="Mbegal - Download video dari link apapun")
    p.add_argument("url", nargs="?", help="Link video (YouTube/TikTok/IG/FB/X/file langsung/dll)")
    p.add_argument("-q", "--quality", default="best",
                   choices=list(QUALITY_FORMATS.keys()),
                   help="Kualitas video: best, 2160, 1440, 1080, 720, 480, 360, worst (default: best)")
    p.add_argument("--audio", action="store_true", help="Download audio saja, jadi MP3")
    p.add_argument("-o", "--output", default="downloads", help="Folder hasil (default: downloads/)")
    p.add_argument("--info", action="store_true", help="Lihat info & format saja, tanpa download")
    p.add_argument("--batch", metavar="FILE", help="Download banyak link dari file teks (1 link per baris)")
    p.add_argument("--playlist", action="store_true", help="Ikut download seluruh playlist (default: video tunggal saja)")
    p.add_argument("--cookies", metavar="FILE", help="File cookies.txt untuk video yang butuh login")
    args = p.parse_args()

    urls = []
    if args.batch:
        with open(args.batch, encoding="utf-8") as f:
            urls = [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
    elif args.url:
        urls = [args.url]
    else:
        p.print_help()
        sys.exit(1)

    if args.info:
        show_info(urls[0])
        return

    ok, fail = 0, 0
    for u in urls:
        if download_one(u, args):
            ok += 1
        else:
            fail += 1
    print(f"\n=== Selesai: {ok} berhasil, {fail} gagal. Folder: {os.path.abspath(args.output)} ===")

if __name__ == "__main__":
    main()
