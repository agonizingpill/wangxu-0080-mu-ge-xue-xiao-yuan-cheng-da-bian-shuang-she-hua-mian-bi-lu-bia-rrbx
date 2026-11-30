"""Expose room calibration and privacy witness workflows."""
from fastapi import APIRouter
from domain import camera_routes, plan_routes

router=APIRouter()
router.include_router(camera_routes.router)
router.include_router(plan_routes.router)
