import asyncio
import logging
import os
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

from app.bnet_service import close_http_client  # noqa: E402
from app.db import close_db_client  # noqa: E402
from app.ratelimit import rate_limit_middleware  # noqa: E402
from app.routes import router as forever_router  # noqa: E402
from app.sync_service import (  # noqa: E402
    mark_api_request_end,
    load_active_calibration,
    mark_api_request_start,
    rescore_if_model_changed,
)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    rescore_task = None
    if os.getenv("TURSO_DATABASE_URL"):
        await load_active_calibration()
        rescore_task = asyncio.create_task(rescore_if_model_changed())
    yield
    if rescore_task and not rescore_task.done():
        rescore_task.cancel()
    await close_db_client()
    await close_http_client()


app = FastAPI(title="Raiderz-Forever API", lifespan=lifespan)


async def track_api_activity(request, call_next):
    mark_api_request_start()
    try:
        return await call_next(request)
    finally:
        mark_api_request_end()


# Middleware added later wraps the earlier ones. CORS goes last so that even 429
# responses carry CORS headers and the browser can read them.
app.middleware("http")(track_api_activity)
app.middleware("http")(rate_limit_middleware)

# Comma-separated list, e.g. "https://user.github.io,http://localhost:5173".
_cors_origins = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Admin-Token"],
)

app.include_router(forever_router)


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "raiderz-forever-api"}
