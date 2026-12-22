"""Vidlora website + optional authorized public-media resolver for Railway.

This service does not bypass login, DRM, privacy settings, creator restrictions,
or remove watermarks. Use it only for media you are allowed to save.
"""
import asyncio
import base64
from collections import defaultdict, deque
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import shutil
import tempfile
import time
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.background import BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import yt_dlp

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
PUBLIC_URL = os.getenv("VIDLORA_PUBLIC_URL", "").strip().rstrip("/")
ALLOWED_ORIGINS = [
    value.strip()
    for value in os.getenv(
        "VIDLORA_ALLOWED_ORIGINS",
        "https://vidlora.download,https://www.vidlora.download,http://localhost:8765",
    ).split(",")
    if value.strip()
]
ENABLE_SOCIAL = os.getenv("VIDLORA_ENABLE_SOCIAL", "true").lower() == "true"
MAX_VIDEO_MB = max(5, min(200, int(os.getenv("VIDLORA_MAX_VIDEO_MB", "80"))))
MAX_VIDEO_BYTES = MAX_VIDEO_MB * 1024 * 1024
# Set this as a Railway variable so short-lived links remain valid after restarts.
SECRET = os.getenv("VIDLORA_SIGNING_KEY") or secrets.token_urlsafe(48)
TOKEN_TTL_SECONDS = max(600, min(3600, int(os.getenv("VIDLORA_TOKEN_TTL_SECONDS", "1800"))))

app = FastAPI(title="Vidlora", docs_url=None, redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

# Starter-level in-memory limits. Add distributed limits / bot protection before scaling.
_limiter: dict[str, deque] = defaultdict(deque)
_download_lock = asyncio.Semaphore(1)


class ResolveRequest(BaseModel):
    url: str = Field(min_length=12, max_length=2000)
    source: str = Field(default="", max_length=30)
    authorized: bool = False


def get_platform(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.username or parts.password:
        raise HTTPException(400, detail="Public HTTPS links only.")
    host = (parts.hostname or "").lower().rstrip(".")
    allowed = {
        "youtube": ("youtube.com", "youtu.be"),
        "instagram": ("instagram.com",),
        "tiktok": ("tiktok.com",),
    }
    for platform, domains in allowed.items():
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return platform
    raise HTTPException(400, detail="Only public YouTube, Instagram or TikTok video links are supported by this service.")


def enforce_rate_limit(key: str, count: int, window: int) -> None:
    now = time.monotonic()
    queue = _limiter[key]
    while queue and queue[0] < now - window:
        queue.popleft()
    if len(queue) >= count:
        raise HTTPException(429, detail="Too many requests. Please try again later.")
    queue.append(now)


def extractor_options() -> dict:
    return {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "socket_timeout": 15,
        "retries": 1,
        "fragment_retries": 1,
        "extractor_retries": 1,
        "playlistend": 1,
        "js_runtimes": {"node": {}},
        "ignoreerrors": False,
    }


def get_metadata(url: str) -> dict:
    with yt_dlp.YoutubeDL(extractor_options()) as downloader:
        info = downloader.extract_info(url, download=False)
    if not isinstance(info, dict):
        raise ValueError("No downloadable information returned by source.")
    if info.get("_type") == "playlist":
        raise ValueError("Only individual video links are supported.")
    return info


def sign_url(url: str, max_age: int = TOKEN_TTL_SECONDS) -> str:
    payload = {"u": url, "e": int(time.time()) + max_age}
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    signature = hmac.new(SECRET.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return raw + "." + signature


def unsign(token: str) -> str:
    try:
        raw, signature = token.rsplit(".", 1)
        expected = hmac.new(SECRET.encode(), raw.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("invalid signature")
        data = json.loads(base64.urlsafe_b64decode(raw + ("=" * (-len(raw) % 4))))
        if int(data["e"]) < int(time.time()):
            raise ValueError("expired")
        url = data["u"]
        get_platform(url)
        return url
    except Exception as exc:
        raise HTTPException(403, detail="Download link expired or invalid. Check the video link again to create a fresh download.") from exc


def public_base_for(request: Request) -> str:
    """Return the externally reachable base URL, including Railway's assigned domain."""
    if PUBLIC_URL:
        return PUBLIC_URL
    railway_domain = os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip()
    if railway_domain:
        if "://" in railway_domain:
            return railway_domain.rstrip("/")
        return "https://" + railway_domain.rstrip("/")
    forwarded_host = request.headers.get("x-forwarded-host", "").split(",")[0].strip()
    host = forwarded_host or request.headers.get("host", "").split(",")[0].strip()
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    scheme = forwarded_proto or request.url.scheme or "https"
    if not host:
        host = request.url.netloc
    if host.startswith("localhost") or host.startswith("127.0.0.1"):
        scheme = request.url.scheme or "http"
    return f"{scheme}://{host}".rstrip("/")


def enforce_video_size(progress: dict) -> None:
    if progress.get("status") == "downloading" and (progress.get("downloaded_bytes") or 0) > MAX_VIDEO_BYTES:
        raise yt_dlp.utils.DownloadError("Maximum permitted file size exceeded")


def download_video(url: str, folder: Path) -> Path:
    options = extractor_options()
    options.update(
        {
            "skip_download": False,
            "format": "b[ext=mp4][height<=720]/bv*[height<=720]+ba/b[height<=720]",
            "outtmpl": str(folder / "vidlora.%(ext)s"),
            "restrictfilenames": True,
            "max_filesize": MAX_VIDEO_BYTES,
            "progress_hooks": [enforce_video_size],
            "merge_output_format": "mp4",
            "continuedl": False,
            "overwrites": False,
        }
    )
    with yt_dlp.YoutubeDL(options) as downloader:
        downloader.download([url])
    files = [path for path in folder.iterdir() if path.is_file() and not path.name.endswith(".part")]
    if not files:
        raise ValueError("No completed video file could be downloaded from this source.")
    path = max(files, key=lambda item: item.stat().st_size)
    if path.stat().st_size > MAX_VIDEO_BYTES:
        raise ValueError("This video is too large for this service.")
    return path


@app.get("/health")
def health():
    return {"ok": True, "downloads_enabled": ENABLE_SOCIAL, "max_video_mb": MAX_VIDEO_MB}


@app.post("/api/resolve")
async def resolve(data: ResolveRequest, request: Request):
    if not ENABLE_SOCIAL:
        raise HTTPException(503, detail="Social video processing is disabled by the site owner.")
    if not data.authorized:
        raise HTTPException(400, detail="Confirm you own this video or have permission to save it.")
    get_platform(data.url)
    client_ip = request.client.host if request.client else "unknown"
    enforce_rate_limit("resolve:" + client_ip, 8, 600)
    try:
        info = await asyncio.wait_for(asyncio.to_thread(get_metadata, data.url), timeout=45)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            422,
            detail="Unable to check this public video. The source may require sign-in, block the server, or restrict downloads.",
        ) from exc
    if info.get("is_live"):
        raise HTTPException(422, detail="Live streams are not supported.")
    if info.get("filesize") and info["filesize"] > MAX_VIDEO_BYTES:
        raise HTTPException(422, detail=f"This video is larger than the current {MAX_VIDEO_MB} MB limit.")
    token = sign_url(data.url)
    public_base = public_base_for(request)
    return {
        "title": str(info.get("title") or "Video").strip()[:150],
        "formats": [
            {
                "label": "Best available video (up to 720p)",
                "url": public_base + "/api/download/" + token,
                "ext": "mp4",
            }
        ],
    }


@app.get("/api/download/{token}")
async def download(token: str, request: Request, background_tasks: BackgroundTasks):
    if not ENABLE_SOCIAL:
        raise HTTPException(503, detail="Social video processing is disabled.")
    url = unsign(token)
    client_ip = request.client.host if request.client else "unknown"
    enforce_rate_limit("download:" + client_ip, 4, 3600)
    folder = Path(tempfile.mkdtemp(prefix="vidlora-"))
    try:
        async with _download_lock:
            path = await asyncio.wait_for(asyncio.to_thread(download_video, url, folder), timeout=300)
        background_tasks.add_task(shutil.rmtree, str(folder), ignore_errors=True)
        media_type = "video/mp4" if path.suffix.lower() == ".mp4" else "application/octet-stream"
        return FileResponse(
            path,
            media_type=media_type,
            filename="vidlora-video" + path.suffix,
            background=background_tasks,
        )
    except HTTPException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(
            422,
            detail="The download failed. The source may block automated access or may not permit this file.",
        ) from exc


# Mount static site last so API and health routes take precedence.
app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="website")
