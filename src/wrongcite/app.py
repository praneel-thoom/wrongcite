"""The website: upload one PDF, watch progress, read the results."""
from __future__ import annotations

import ipaddress
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from . import config
from .backup import Backup
from .jobs import Jobs, LimitReached, QueueFull
from .judge import Judge

_PAGE = Path(__file__).parent / "static" / "index.html"
_POLICY = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
           "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")


def _visitor(request: Request) -> str:
    """The caller's address. IPv6 users get a whole /64, so that counts as one."""
    host = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if address.version == 6 and not address.ipv4_mapped:
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(getattr(address, "ipv4_mapped", None) or address)


def create_app(jobs: Jobs | None = None, start_worker: bool = True, backup: Backup | None = None,
               judge: Judge | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if backup:
            backup.restore()
        app.state.jobs = jobs or Jobs(config.DATA_DIR, judge=judge)
        if backup:
            threading.Thread(target=backup.work, daemon=True).start()
        if start_worker:
            threading.Thread(target=app.state.jobs.work, daemon=True).start()
        yield
        app.state.jobs.stopping = True
        app.state.jobs.wake.set()
        if backup:
            backup.finish()

    app = FastAPI(title="wrongcite", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Refuse a large body before it is read. The multipart wrapper is small.
        length = request.headers.get("content-length", "")
        if request.method == "POST" and request.url.path == "/api/jobs":
            if not length.isdigit():
                return _refuse(411, "The upload has no size.")
            if int(length) > config.MAX_MB * 1024 * 1024 + 10_000:
                return _refuse(413, f"The limit is {config.MAX_MB} MB.")
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = _POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/")
    def page():
        return FileResponse(_PAGE)

    @app.get("/app.js")
    def script():
        return FileResponse(_PAGE.with_name("app.js"), media_type="text/javascript")

    @app.get("/api/limits")
    def limits():
        return {"mb": config.MAX_MB, "pages": config.MAX_PAGES,
                "citations": config.MAX_CITATIONS, "papers": config.MAX_PER_VISITOR, "hours": config.KEEP_HOURS}

    @app.post("/api/jobs", status_code=201)
    def upload(request: Request, file: UploadFile):
        pdf = file.file.read(config.MAX_MB * 1024 * 1024 + 1)
        if len(pdf) > config.MAX_MB * 1024 * 1024:
            raise HTTPException(413, f"The limit is {config.MAX_MB} MB.")
        if not pdf.startswith(b"%PDF"):
            raise HTTPException(415, "That file isn't a PDF.")
        try:
            return {"id": request.app.state.jobs.add(file.filename or "paper.pdf", pdf, _visitor(request))}
        except LimitReached as e:
            raise HTTPException(429, str(e))
        except QueueFull:
            raise HTTPException(503, "Too many papers are waiting. Please try again in a few minutes.")

    @app.get("/api/jobs/{job}")
    def status(request: Request, job: str):
        found = request.app.state.jobs.get(job)
        if not found:
            raise HTTPException(404, "This check doesn't exist or has been deleted.")
        return found

    @app.post("/api/jobs/{job}/retry")
    def retry(request: Request, job: str):
        if not request.app.state.jobs.retry(job):
            raise HTTPException(409, "This check can't be continued.")
        return {"ok": True}

    return app


def _refuse(status: int, message: str):
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": message}, status)
