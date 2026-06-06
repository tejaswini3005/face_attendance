import time
import traceback
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from .routes import employees, attendance, auth, users, permissions
from .config import settings
import os

os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"

limiter = Limiter(key_func=get_remote_address, default_limits=["200/minute"])

app = FastAPI(
    title="Face Attendance System",
    version="1.0.0",
    docs_url="/docs" if getattr(settings, "DEBUG", False) else None,
    redoc_url=None,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# ── CORS ───────────────────────────────────────────────────────────────────
_allowed_origins = (
    settings.ALLOWED_ORIGINS.split(",")
    if getattr(settings, "ALLOWED_ORIGINS", None)
    else ["*"]
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# ── Security headers + request size limit ─────────────────────────────────
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10MB

@app.middleware("http")
async def security_middleware(request: Request, call_next):
    # Block oversized requests
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > MAX_UPLOAD_SIZE:
        return JSONResponse(status_code=413, content={"message": "Request too large"})
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

# ── Request / response logger ──────────────────────────────────────────────
@app.middleware("http")
async def log_requests(request: Request, call_next):
    t0 = time.perf_counter()
    print(f"➡️  {request.method} {request.url.path}")
    try:
        response = await call_next(request)
    except Exception:
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"code": "INTERNAL_ERROR", "message": "An unexpected server error occurred."},
        )
    elapsed = round((time.perf_counter() - t0) * 1000)
    print(f"⬅️  {response.status_code} ({elapsed}ms)")
    return response

# ── Global exception handlers ──────────────────────────────────────────────
@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    return JSONResponse(
        status_code=404,
        content={"code": "NOT_FOUND", "message": f"Route {request.url.path} not found"},
    )

@app.exception_handler(405)
async def method_not_allowed(request: Request, exc):
    return JSONResponse(
        status_code=405,
        content={"code": "METHOD_NOT_ALLOWED", "message": f"{request.method} not allowed on {request.url.path}"},
    )

@app.exception_handler(500)
async def server_error_handler(request: Request, exc):
    traceback.print_exc()
    return JSONResponse(
        status_code=500,
        content={"code": "INTERNAL_ERROR", "message": "An unexpected server error occurred."},
    )

# ── Health check ───────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "version": app.version}

# ── Routers ────────────────────────────────────────────────────────────────
app.include_router(employees.router,   prefix="/api",            tags=["Employees"])
app.include_router(attendance.router,  prefix="/api/attendance", tags=["Attendance"])
app.include_router(auth.router,        prefix="/api",            tags=["Authentication"])
app.include_router(users.router,       prefix="/api",            tags=["Users"])
app.include_router(permissions.router, prefix="/api",            tags=["Permissions"])

# ── Serve React frontend ───────────────────────────────────────────────────
_frontend = os.path.join(os.path.dirname(__file__), "..", "frontend", "build")
if os.path.isdir(_frontend):
    app.mount("/static", StaticFiles(directory=os.path.join(_frontend, "static")), name="static")

    @app.get("/{full_path:path}")
    async def serve_frontend(full_path: str):
        return FileResponse(os.path.join(_frontend, "index.html"))
