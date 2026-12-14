#!/usr/bin/env python3
"""Posting 1 gambar ATAU 1 Reel (video.mp4) ke Instagram lewat Graph API, dengan pengaman.
Pakai:  python publish.py queue/001-salam-kenal [--dry-run] [--skip-url-check]
Env:    IG_TOKEN (secret), IG_USER_ID, GITHUB_REPOSITORY, GITHUB_SHA/GITHUB_REF_NAME
Token TIDAK PERNAH dicetak. Tanpa --dry-run, meta.json harus "approved": true.
"""
import argparse, json, os, pathlib, shutil, struct, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

HOST = os.environ.get("IG_GRAPH_HOST", "https://graph.facebook.com")
VER = os.environ.get("IG_GRAPH_VERSION", "v23.0")
DISCLAIMER = "Info ini bersifat edukasi umum"
HASHTAG = "#logikatubuh"

def die(msg):
    print("ERROR:", msg); sys.exit(1)

def jpeg_size(path):
    b = pathlib.Path(path).read_bytes()
    if b[:2] != b"\xff\xd8":
        die("image.jpg bukan JPEG (Instagram API hanya menerima JPEG)")
    i = 2
    while i < len(b):
        if b[i] != 0xFF: i += 1; continue
        m = b[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", b[i + 5:i + 9]); return w, h
        i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    die("ukuran JPEG tidak terbaca")


MAX_VIDEO_MB = 300

def video_check(path):
    """Cek ringan file Reel. ffprobe dipakai bila ada; tanpa ffprobe hanya cek ukuran dan penanda MP4."""
    size = pathlib.Path(path).stat().st_size
    if size > MAX_VIDEO_MB * 1024 * 1024: die(f"video lebih dari {MAX_VIDEO_MB} MB")
    head = pathlib.Path(path).open("rb").read(12)
    if head[4:8] != b"ftyp": die("video.mp4 bukan berkas MP4/MOV yang valid")
    if shutil.which("ffprobe"):
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
            "stream=codec_name,width,height:format=duration", "-of", "json", str(path)], capture_output=True, text=True)
        try:
            info = json.loads(out.stdout); st = info["streams"][0]; dur = float(info["format"]["duration"])
        except Exception:
            die("ffprobe tidak bisa membaca video")
        w, h = st["width"], st["height"]
        if not (3 <= dur <= 90): die(f"durasi {dur:.1f} dtk di luar 3..90 dtk")
        if abs(w / h - 9 / 16) > 0.02: die(f"rasio {w}x{h} bukan 9:16")
        if st.get("codec_name") != "h264": die(f"codec {st.get('codec_name')} (harus h264)")
        print(f"OK  video {w}x{h}, {dur:.1f} dtk, {size/1048576:.1f} MB")
    else:
        print(f"WARN ffprobe tidak ada; hanya cek ukuran ({size/1048576:.1f} MB) dan penanda MP4")

def call(method, path, params):
    token = os.environ.get("IG_TOKEN") or die("IG_TOKEN belum diisi")
    params = dict(params, access_token=token)
    url = f"{HOST}/{VER}/{path}"
    data = None
    if method == "GET":
        url += "?" + urllib.parse.urlencode(params)
    else:
        data = urllib.parse.urlencode(params).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method), timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace").replace(token, "***")
        die(f"Graph API {e.code}: {body}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("post_dir")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-url-check", action="store_true")
    a = ap.parse_args()
    d = pathlib.Path(a.post_dir)
    cap = (d / "caption.txt").read_text(encoding="utf-8").strip()
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    img = d / "image.jpg"
    vid = d / "video.mp4"
    reel = vid.exists()
    if not reel and not img.exists(): die("folder harus berisi image.jpg atau video.mp4")
    if reel and img.exists(): die("folder berisi image.jpg DAN video.mp4; pilih salah satu")
    posted = d / "posted.json"

    if posted.exists(): die(f"sudah pernah diposting: {posted.read_text()}")
    if DISCLAIMER not in cap: die("caption wajib memuat disclaimer edukasi umum")
    if HASHTAG not in cap: die("caption wajib memuat #logikatubuh")
    if len(cap) > 2200: die("caption lebih dari 2200 karakter")
    if reel:
        video_check(vid)
        fname = "video.mp4"
    else:
        w, h = jpeg_size(img)
        ratio = w / h
        if not (0.8 <= ratio <= 1.91): die(f"rasio {w}x{h} di luar 4:5 .. 1.91:1")
        print(f"OK  gambar {w}x{h}, caption {len(cap)} karakter")
        fname = "image.jpg"

    repo = os.environ.get("GITHUB_REPOSITORY", "OWNER/REPO")
    ref = os.environ.get("GITHUB_SHA") or os.environ.get("GITHUB_REF_NAME", "main")
    url = f"https://raw.githubusercontent.com/{repo}/{ref}/{d.as_posix()}/{fname}"
    print("URL media:", url)
    if not a.skip_url_check:
        try:
            rq = urllib.request.Request(url, headers={"Range": "bytes=0-1023"} if reel else {})
            r = urllib.request.urlopen(rq, timeout=30)
            ct = r.headers.get("Content-Type", "")
            ok_ct = ("video" in ct or "octet-stream" in ct) if reel else ("image" in ct)
            if r.status not in (200, 206) or not ok_ct: die(f"URL tidak valid ({r.status}, {ct})")
            print(f"OK  URL media bisa diakses publik (Content-Type: {ct})")
        except urllib.error.URLError as e:
            die(f"URL media tidak bisa diakses: {e} (repo harus publik dan file sudah di-push)")

    if a.dry_run:
        print("DRY RUN selesai. Tidak ada yang diposting."); return
    if not meta.get("approved"): die('meta.json belum "approved": true')

    uid = os.environ.get("IG_USER_ID") or die("IG_USER_ID belum diisi")
    if reel:
        p = {"media_type": "REELS", "video_url": url, "caption": cap, "share_to_feed": "true"}
        if meta.get("thumb_offset_ms") is not None: p["thumb_offset"] = int(meta["thumb_offset_ms"])
        tries, wait = 90, 10   # video diproses lebih lama: sampai 15 menit
    else:
        p = {"image_url": url, "caption": cap}
        if meta.get("alt_text"): p["alt_text"] = meta["alt_text"]
        tries, wait = 30, 4
    c = call("POST", f"{uid}/media", p)["id"]
    print("container dibuat:", c)
    for _ in range(tries):
        s = call("GET", c, {"fields": "status_code,status"})
        if s.get("status_code") == "FINISHED": break
        if s.get("status_code") in ("ERROR", "EXPIRED"): die(f"container gagal: {s}")
        time.sleep(wait)
    else:
        die(f"container belum FINISHED setelah {tries * wait // 60} menit")
    mid = call("POST", f"{uid}/media_publish", {"creation_id": c})["id"]
    info = call("GET", mid, {"fields": "permalink,timestamp"})
    posted.write_text(json.dumps({"media_id": mid, **info}, indent=2))
    print("TERPOSTING:", info.get("permalink"))

if __name__ == "__main__":
    main()
