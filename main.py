from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import os
from database.db import init_db
from routers.admin import router as admin_router
from routers import patients, doctors, appointments, insurance, voice, auth

try:
    from routers import patient_portal
    _has_portal = True
except ImportError:
    _has_portal = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(
    title="VoiceCare AI API",
    version="1.0.0",
    lifespan=lifespan
)

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:5173,http://localhost:3000"
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(admin_router)
app.include_router(auth.router,         prefix="/api/auth",         tags=["Auth"])
app.include_router(patients.router,     prefix="/api/patients",     tags=["Patients"])
app.include_router(doctors.router,      prefix="/api/doctors",      tags=["Doctors"])
app.include_router(appointments.router, prefix="/api/appointments", tags=["Appointments"])
app.include_router(insurance.router,    prefix="/api/insurance",    tags=["Insurance"])
app.include_router(voice.router,        prefix="/api/voice",        tags=["Voice"])

if _has_portal:
    app.include_router(patient_portal.router, prefix="/api/portal", tags=["Patient Portal"])


@app.get("/")
async def root():
    return {"message": "VoiceCare AI is running", "docs": "/docs"}