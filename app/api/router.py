"""Root API router aggregator."""

from fastapi import APIRouter

from app.api.v1 import appointments, auth, clinics, doctors

api_v1_router = APIRouter()
api_v1_router.include_router(auth.router)
api_v1_router.include_router(clinics.router)
api_v1_router.include_router(doctors.router)
api_v1_router.include_router(appointments.router)
