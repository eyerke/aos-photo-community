"""Local engine app with Wave 13 pro routes, Wave 14 export routes, and Wave 16 snapshots."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI

from aos_engine.api import create_app as create_engine_app
from aos_photo.delivery_recovery import recover_deliveries
from aos_photo.routes_color import router as color_router
from aos_photo.routes_export import router as export_router
from aos_photo.routes_pro import router as pro_router
from aos_photo.routes_snapshots import router as snapshots_router


def create_app(root: Path | None = None) -> FastAPI:
    app = create_engine_app(root)
    recover_deliveries(app.state.engine.db)
    app.state.engine.automation.publish(force=True)
    app.include_router(pro_router)
    app.include_router(export_router)
    app.include_router(snapshots_router)
    app.include_router(color_router)
    return app
