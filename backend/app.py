import time
import traceback
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from .routes import employees, attendance, auth, users
from .config import settings
import os
os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"

app = FastAPI(
    title="Face Attendance System",
    version="1.0.0",
    docs_url="/docs" if getattr(settings, "DEBUG", False) else None,
    redoc_url=None,
)

# ── CORS ───────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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
# employees.router defines:  POST /register, GET /employees, GET /employees/{id},
#                             DELETE /employees/{id}, PUT /employees/{id}/name,
#                             PUT /employees/{id}/face,
#                             GET /admin/search/{lms_id}, GET /admin/stats
# → prefix "/api" gives:     /api/register, /api/employees, /api/admin/search/...
app.include_router(
    employees.router,
    prefix="/api",
    tags=["Employees"],
)

# attendance.router defines:  POST /verify, POST /auto-search, GET /logs, GET /logs/{id}
# → prefix "/api/attendance" gives: /api/attendance/verify, /api/attendance/auto-search
app.include_router(
    attendance.router,
    prefix="/api/attendance",
    tags=["Attendance"],
)

# auth.router defines:  POST /login
# → prefix "/api" gives: /api/login
app.include_router(
    auth.router,
    prefix="/api",
    tags=["Authentication"],
)

# users.router defines:  POST /admin/users, GET /admin/users, DELETE /admin/users/{id}
# → prefix "/api" gives: /api/admin/users
app.include_router(
    users.router,
    prefix="/api",
    tags=["Users"],
)