import base64, os, re, shutil, subprocess, tempfile
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse

APP_DIR = Path(__file__).parent
COOKIE = "/tmp/cookies.txt"
YT_RE = re.compile(r"^https?://(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be)/")
API_KEY = os.environ.get("API_KEY", "")

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


def auth(x_api_key: str = Header(default="")):
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(401, "bad api key")


@app.on_event("startup")
def write_cookies():
    b64 = os.environ.get("COOKIES_B64", "").strip()
    if b64:
        Path(COOKIE).write_bytes(base64.b64decode(b64))


def base_args():
    a = ["--no-playlist", "--no-warnings", "--no-progress"]
    if os.path.exists(COOKIE):
        a += ["--cookies", COOKIE]
    a += ["--extractor-args", "youtube:player_client=web_safari,tv,web",
          "--js-runtimes", "deno"]
    return a


def check(url: str):
    if not YT_RE.match(url):
        raise HTTPException(400, "Sirf YouTube link chalega")


def run(args, timeout):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "Timeout")


@app.get("/", response_class=HTMLResponse)
def index():
    return (APP_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/health")
def health():
    n = 0
    if os.path.exists(COOKIE):
        n = sum(1 for l in open(COOKIE, encoding="utf-8") if "\t" in l)
    return {"ok": True, "cookies": n}


@app.get("/api/formats")
def formats(url: str = Query(...), _=Depends(auth)):
    check(url)
    p = run(["yt-dlp", *base_args(), "-J", url], 90)
    if p.returncode != 0:
        lines = (p.stderr or "").strip().splitlines()
        raise HTTPException(502, lines[-1] if lines else "fetch fail")

    import json
    d = json.loads(p.stdout)
    seen, out = set(), []
    for f in d.get("formats") or []:
        v = f.get("vcodec")
        h = f.get("height")
        if not v or v == "none" or not h or h in seen:
            continue
        seen.add(h)
        out.append({
            "format_id": f.get("format_id"),
            "height": h,
            "fps": f.get("fps"),
            "ext": f.get("ext"),
            "filesize": f.get("filesize") or f.get("filesize_approx"),
            "has_audio": bool(f.get("acodec")) and f.get("acodec") != "none",
        })
    out.sort(key=lambda x: x["height"], reverse=True)

    return {"title": d.get("title"), "duration": d.get("duration"),
            "thumbnail": d.get("thumbnail"), "formats": out}


def serve(bg, outdir, media, name_ext):
    files = [f for f in Path(outdir).iterdir() if f.is_file()]
    if not files:
        shutil.rmtree(outdir, ignore_errors=True)
        raise HTTPException(502, "File nahi bani")
    path = max(files, key=lambda f: f.stat().st_size)
    bg.add_task(shutil.rmtree, outdir, True)
    return FileResponse(path, media_type=media, filename=path.name, background=bg)


@app.get("/api/download")
def download(bg: BackgroundTasks, url: str = Query(...), format_id: str = Query(""),
             _=Depends(auth)):
    check(url)
    outdir = tempfile.mkdtemp(prefix="ytgrab-")
    fmt = f"{format_id}+ba/{format_id}/bv*+ba/b" if format_id else "bv*[height<=720]+ba/b[height<=720]/b"
    cmd = ["yt-dlp", *base_args(), "--max-filesize", "200M", "-f", fmt,
           "--merge-output-format", "mp4",
           "-o", os.path.join(outdir, "%(title).70B [%(id)s].%(ext)s"), url]
    p = run(cmd, 900)
    if p.returncode != 0:
        shutil.rmtree(outdir, ignore_errors=True)
        lines = (p.stderr or "").strip().splitlines()
        raise HTTPException(502, lines[-1] if lines else "download fail")
    return serve(bg, outdir, "video/mp4", "mp4")


@app.get("/api/audio")
def audio(bg: BackgroundTasks, url: str = Query(...), _=Depends(auth)):
    check(url)
    outdir = tempfile.mkdtemp(prefix="ytgrab-")
    cmd = ["yt-dlp", *base_args(), "-f", "ba/b", "-x",
           "--audio-format", "mp3", "--audio-quality", "0",
           "-o", os.path.join(outdir, "%(title).70B [%(id)s].%(ext)s"), url]
    p = run(cmd, 900)
    if p.returncode != 0:
        shutil.rmtree(outdir, ignore_errors=True)
        lines = (p.stderr or "").strip().splitlines()
        raise HTTPException(502, lines[-1] if lines else "audio fail")
    return serve(bg, outdir, "audio/mpeg", "mp3")
