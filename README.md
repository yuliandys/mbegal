# Mbegal — Video Downloader

Tool download video dari link apapun, berbasis **yt-dlp** (support 1000+ situs)
+ fallback link file langsung.

## Situs yang didukung (contoh)
YouTube, TikTok, Instagram (post/reel*), Facebook, X/Twitter, Vimeo,
Dailymotion, Twitch, Reddit, Pinterest, SoundCloud, Bilibili, dan link
file langsung `.mp4 / .webm / .mkv / .mov / .mp3`.
Halaman web lain yang memutar video HLS (.m3u8) / DASH (.mpd) juga bisa
lewat **Sniffer** di Web UI (butuh install tambahan, lihat bawah).

\* Instagram/Facebook kadang butuh login → pakai `--cookies` (lihat bawah).
Video dari layanan streaming berbayar ber-DRM (Netflix, Disney+, dll)
**tidak bisa** didownload tool apapun — itu memang dikunci DRM.

## Install

**Linux / Termux:**
```bash
bash install.sh
```

**Windows:**
```
install.bat
```

Butuh: Python 3.8+ dan ffmpeg (untuk menggabungkan video+audio kualitas
terbaik dan untuk mode MP3).

**Opsional — Sniffer** (menangkap stream dari halaman web sembarang):
```bash
bash install-sniffer.sh     # Windows: install-sniffer.bat
```
Ini memasang Playwright + Chromium (±500 MB). Tanpa ini Web UI tetap
jalan normal untuk situs-situs yt-dlp. Di Termux/Android Sniffer umumnya
tidak bisa jalan (Chromium Playwright), Mbegal tetap berfungsi tanpanya.

## Versi Web UI

```bash
bash install.sh        # sekali saja
./start-web.sh         # Windows: start-web.bat
```
Lalu buka **http://localhost:8090** di browser.

### Versi Satu File (zipapp)
```bash
bash build-singlefile.sh    # menghasilkan dist/mbegal.pyz (±11 MB)
python3 dist/mbegal.pyz    # jalan di mana saja, tanpa install folder
```
Satu file itu berisi Web UI + yt-dlp. Folder `downloads/`, `notes.json`,
dan `password.txt` dibuat di folder tempat kamu menjalankannya.
Sniffer aktif hanya bila Playwright terpasang di Python yang dipakai.

Fitur Web UI (v3.1):
- Tempel 1 atau banyak link (1 baris 1 link), tombol **Tempel** dari clipboard
- Tombol **Cek Info**: lihat judul, durasi, thumbnail & kualitas yang tersedia
- **Alur download bertingkat**: yt-dlp langsung → bila gagal, **Sniffer**
  membuka halaman di Chromium, memutar video, dan menangkap stream
  aslinya (HLS/DASH/file). Kandidat diukur resolusi + durasinya dan
  diurutkan dari kualitas tertinggi. Playlist **ber-DRM terdeteksi dan
  dilewati** dengan pesan jelas.
- Tombol **Tembus Iklan** (mode Smart): Sniffer memblokir jaringan iklan,
  menutup overlay/pop-up, klik Skip Ad, dan membuang hasil unduhan
  < 45 detik (kemungkinan iklan) selama masih ada kandidat lain.
- Tombol **Pindai Halaman**: menemukan banyak video dalam 1 halaman,
  tampil sebagai daftar centang — unduh hanya yang dipilih. Ada pilihan
  "Pindai pakai browser" di Pengaturan lanjutan (lebih dalam: menangkap
  juga yang dimuat JavaScript, membaca daftar file dari JSON halaman,
  menampilkan thumbnail; item yang berbagi URL yang sama diunduh lewat
  mode **pick** — Mbegal membuka halaman dan mengklik nama file-nya).
- **Pengaturan lanjutan**: Link stream manual (master.m3u8/.mpd),
  Referer, dan Cookie dari browser (Chrome/Edge/Firefox/Brave/Chromium).
- Pilih kualitas / mode Audio MP3, klik **Download**
- **Semua hasil dipaksa jadi .mp4** (remux; bila gagal, encode ulang
  H.264/AAC) kecuali mode MP3.
- **Antrean unduhan**: maks 2 berjalan paralel, sisanya antre
  (atur dengan env `VDL_MAX_PARALLEL`); tiap job punya folder kerja sendiri
- Progress bar realtime per video (persen, kecepatan, ETA) + **log per job**
- **Deteksi file kembar**: file dengan isi identik (fingerprint ukuran +
  hash) tidak disimpan dua kali; salinan otomatis dibuang dan ditandai
  "Sudah ada (kembar)"
- Daftar hasil: **Putar** langsung di browser, **Simpan** ke perangkat, **Hapus**
- Tombol **Hapus selesai / Hapus gagal** untuk membersihkan daftar proses
- Mode Smart juga **kembali ke halaman asal bila tab dibajak** iklan ke
  situs lain (maks 3x), dan pengiriman file hasil memakai jalur cepat
  kernel (sendfile) agar unduhan ke HP kencang
- **Catatan online**: scratchpad teks yang tersimpan otomatis dan
  tersinkron antar perangkat (panel Catatan / tab bawah di HP)
- **Bookmarklet** "Kirim ke Mbegal": seret ke bookmark bar; klik di halaman
  video mana pun untuk mengirim linknya ke Mbegal (`?url=` juga didukung)
- Di HP tampil 3 tab bawah (Tambah / Unduhan / Catatan); tema mengikuti
  terang/gelap sistem

Ganti port: `PORT=8095 ./start-web.sh`
Akses dari HP/perangkat lain satu WiFi: buka `http://<IP-komputer>:8090`.

### Akses jarak jauh (Tailscale)
Lihat `SERVER.txt`: mode `start-server` untuk LAN/Tailscale privat, dan
`funnel-on` / `funnel-off` untuk Tailscale Funnel (publik — password
WAJIB terisi, script akan menolak menyala tanpa password).

### Password (disarankan bila dibuka ke perangkat lain)
Buat file `password.txt` di folder ini, isi **satu baris** password, lalu
restart server. Browser akan meminta login (username bebas, password yang
menentukan). Atau: `VDL_PASSWORD=xxx ./start-web.sh`.
Tanpa password, Web UI hanya aman di jaringan terpercaya.
Server juga menolak Host asing (anti DNS-rebinding) dan POST non-JSON.

Di Termux: `bash install.sh` lalu `./start-web.sh`, buka
`http://localhost:8090` di browser HP (jalankan `termux-wake-lock` dulu
agar tidak mati saat layar terkunci).

## Cara Pakai (CLI)

```bash
# Download kualitas terbaik (otomatis digabung jadi MP4)
./mbegal.sh "https://www.youtube.com/watch?v=xxxx"

# Pilih kualitas
./mbegal.sh "LINK" -q 720        # 720p
./mbegal.sh "LINK" -q 480        # 480p, lebih hemat

# Audio saja jadi MP3
./mbegal.sh "LINK" --audio

# Lihat info dulu tanpa download
./mbegal.sh --info "LINK"

# Banyak link sekaligus — buat file list.txt (1 link per baris)
./mbegal.sh --batch list.txt

# Playlist penuh (default: hanya 1 video)
./mbegal.sh "LINK_PLAYLIST" --playlist

# Folder hasil lain
./mbegal.sh "LINK" -o /path/folder
```

Windows: ganti `./mbegal.sh` dengan `mbegal.bat`.

## Link Terabox

Mbegal bisa mengunduh video dari link berbagi **Terabox** (terabox.com,
1024terabox.com, mirrobox.com, dan domain cermin lainnya) — yt-dlp tidak
mendukung Terabox, jadi Mbegal memakai API web resmi Terabox
(`terabox.py`): tempel saja link `https://terabox.com/s/...` seperti
biasa, di Web UI maupun CLI. Kalau isinya folder, semua file video di
dalamnya (termasuk subfolder) ikut diunduh; file non-video dilewati.

**Satu syarat dari Terabox sendiri:** API mereka menolak permintaan
tanpa sesi login. Jadi isi dulu **Cookie Terabox** sekali saja:

- Web UI: Pengaturan lanjutan → kolom "Cookie Terabox" → Simpan
  (tersimpan di server, mode 0600, tidak pernah ditampilkan lagi), atau
- file `terabox-cookie.txt` berisi cookie di folder Mbegal, atau
- variabel lingkungan `TERABOX_COOKIE`.

Cara mengambil cookie: login ke terabox.com di browser → tekan F12 →
tab Application/Storage → Cookies → https://www.terabox.com → salin
nilai `ndus` (format isian: `ndus=NILAI;`). Link berbagi ber-password:
tambahkan `&pwd=KATA_SANDI` di akhir link-nya. Catatan: kecepatan
unduh dari Terabox dibatasi oleh server mereka (akun gratis lebih
lambat) — itu kebijakan Terabox, bukan batas Mbegal.

## Video yang butuh login (Instagram private, Facebook, dll)

1. Install ekstensi browser **"Get cookies.txt LOCALLY"**
2. Login ke situsnya di browser, export cookies → simpan `cookies.txt`
3. Jalankan:
```bash
./mbegal.sh "LINK" --cookies cookies.txt
```

## Hasil
Semua file masuk ke folder `downloads/` dengan nama:
`Judul Video [id].mp4`
