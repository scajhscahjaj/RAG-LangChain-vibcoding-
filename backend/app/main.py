from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import admin, auth, chat, conversations, health, public
from .config import get_settings
from .database import SessionLocal, init_db
from .seed import seed_default_admin
from .services.ai import build_ai_provider
from .services.task_runner import IndexTaskRunner
from .services.vector_store import vector_store


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with SessionLocal() as db:
        created = seed_default_admin(db)
        if created:
            logger.warning(
                "Default admin created. Change password after the first login."
            )
    ai = build_ai_provider()
    app.state.ai = ai
    app.state.task_runner = IndexTaskRunner(ai, vector_store, settings)
    await app.state.task_runner.start()
    logger.info("Application ready in AI mode=%s", ai.mode)
    yield
    await app.state.task_runner.stop()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    start = time.perf_counter()
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > (settings.max_upload_mb + 2) * 1024 * 1024:
                return JSONResponse(
                    status_code=413,
                    content={"detail": f"请求体超过 {settings.max_upload_mb} MB 限制"},
                )
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "无效的请求长度"})
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-Ms"] = f"{duration_ms:.1f}"
    logger.info(
        "%s %s status=%s duration=%.1fms request_id=%s",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
        request_id,
    )
    return response


for router in (
    auth.router,
    public.router,
    conversations.router,
    chat.router,
    admin.router,
    health.router,
):
    app.include_router(router, prefix=settings.api_prefix)

frontend_dist = Path(settings.frontend_dist)
assets_dir = frontend_dist / "assets"
if assets_dir.exists():
    app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")


@app.get("/", include_in_schema=False)
def index():
    index_file = frontend_dist / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {
        "name": settings.app_name,
        "message": "后端已启动。前端尚未构建，请在 frontend 目录执行 npm run build。",
        "docs": "/api/docs",
    }


@app.get("/{full_path:path}", include_in_schema=False)
def spa_fallback(full_path: str):
    if full_path.startswith("api/"):
        return JSONResponse(status_code=404, content={"detail": "接口不存在"})
    candidate = frontend_dist / full_path
    if candidate.is_file():
        return FileResponse(candidate)
    index_file = frontend_dist / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return JSONResponse(status_code=404, content={"detail": "页面不存在"})
