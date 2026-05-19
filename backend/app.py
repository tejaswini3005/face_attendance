from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .routes import employees, attendance

app = FastAPI(title="Face Attendance System")

# Allow frontend requests (React dev server)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(employees.router, prefix="/api")
app.include_router(attendance.router, prefix="/api")

print("\n================ REGISTERED ROUTES ================")
for route in app.routes:
    methods = getattr(route, "methods", set())
    print(f"Path: {route.path} | Methods: {list(methods)}")
print("===================================================\n")