import base64, os, re, shutil, subprocess, tempfile
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse

APP_DIR = Path(__file__).parent
COOKIE = "/tmp/cookies.txt"
YT_RE = re.compile(r"^https?://(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be)/")

app = FastAPI()


@app.on_event("startup")
def write_cookies():
    b64 = os.environ.get("COOKIES_B64", "").strip()
    if b64:
        Path(COOKIE).write_bytes(base64.b64decode(b64))


def cookie_args():
    return ["--cookies", COOKIE] if os.path.exists(COOKIE) else []


@app.get("/", response_class=HTMLResponse)
def index():
    return (APP_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/health")
def health():
    n = 0
    if os.path.exists(COOKIE):
        n = sum(1 for l in open(COOKIE, encoding="utf-8") if "\t" in l)
    return {"ok": True, "cookies": n}


@app.get("/api/download")
def download(bg: BackgroundTasks, url: str = Query(...), q: str = "480"):
    if not YT_RE.match(url):
        raise HTTPException(400, "Sirf YouTube link chalega")

    outdir = tempfile.mkdtemp(prefix="ytgrab-")
    h = "480" if q == "480" else "720"

    cmd = [
        "yt-dlp", "--no-playlist", "--no-warnings", "--no-progress",
        *cookie_args(),
        "--extractor-args", "youtube:player_client=web_safari,tv,web",
        "--js-runtimes", "deno",
        "--max-filesize", "200M",
        "-f", f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/b[height<={h}]/b",
        "--merge-output-format", "mp4",
        "-o", os.path.join(outdir, "%(title).70B [%(id)s].%(ext)s"),
        url,
    ]

    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        shutil.rmtree(outdir, ignore_errors=True)
        raise HTTPException(504, "Bahut lambi video — 480p try karo")

    if p.returncode != 0:
        shutil.rmtree(outdir, ignore_errors=True)
        lines = (p.stderr or "").strip().splitlines()
        raise HTTPException(502, lines[-1] if lines else "yt-dlp fail")

    files = [f for f in Path(outdir).iterdir() if f.is_file()]
    if not files:
        shutil.rmtree(outdir, ignore_errors=True)
        raise HTTPException(502, "File nahi bani")

    path = max(files, key=lambda f: f.stat().st_size)
    bg.add_task(shutil.rmtree, outdir, True)
    return FileResponse(path, media_type="video/mp4", filename=path.name, background=bg)
