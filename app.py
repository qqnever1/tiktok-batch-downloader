import shutil
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.background import BackgroundTask
import yt_dlp

app = FastAPI(title="TikTok Batch Downloader")
STATIC = Path(__file__).parent / "static"
ALLOWED = {"tiktok.com", "www.tiktok.com", "m.tiktok.com",
           "vm.tiktok.com", "vt.tiktok.com"}
# на бесплатном Render 512 МБ памяти, поэтому не больше 2 загрузок сразу
SLOTS = threading.Semaphore(2)


class VideoRequest(BaseModel):
    url: str


@app.get("/api/health")
def health():
    return {"ok": True}


@app.post("/api/video")
def video(req: VideoRequest):
    url = req.url.strip()
    parsed = urlparse(url)
    if (parsed.scheme not in {"http", "https"} or len(url.split()) != 1
            or (parsed.hostname or "").lower() not in ALLOWED):
        raise HTTPException(400, "Это не ссылка TikTok")

    workdir = Path(tempfile.mkdtemp(prefix="tt_"))
    opts = {
        "outtmpl": str(workdir / "%(id)s.%(ext)s"),
        # h264 без проблем сохраняется в «Фото» на iPhone
        "format": "best[vcodec^=h264][ext=mp4]/best[vcodec^=avc][ext=mp4]/best[ext=mp4]/best",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 20,
        "retries": 2,
        "max_filesize": 100 * 1024 * 1024,
    }
    try:
        with SLOTS, yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
        path = next(workdir.glob("*.mp4"))
    except Exception as e:
        print(f"Ошибка {url}: {e!r}", flush=True)  # видно в логах Render
        shutil.rmtree(workdir, ignore_errors=True)
        raise HTTPException(422, "Видео недоступно или это не видео")

    # удаляем файл после отправки, чтобы диск не забивался
    return FileResponse(path, media_type="video/mp4", filename=path.name,
                        background=BackgroundTask(shutil.rmtree, workdir, True))


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
