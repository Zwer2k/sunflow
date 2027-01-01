"""HTTP API of the backend (below /api/v1) and the app that serves it."""

from . import (
    analysis,
    battery_modules,
    device_catalog,
    consumer_stats,
    control,
    device_test,
    devices,
    diagnostics,
    direct,
    heat_pump,
    house,
    integration,
    live,
    optimizers,
    plan,
    plan_pictures,
    setup,
    sources,
    system,
    vehicles,
)
from .app import create_app
from .common import router

for _area in (
    system, integration, diagnostics, direct, devices, device_test, setup, sources, plan, vehicles, control, analysis, consumer_stats,
    live, plan_pictures,
    optimizers,
    battery_modules,
    house,
    heat_pump,
    device_catalog,
):
    router.include_router(_area.router)

__all__ = ["create_app", "router"]
