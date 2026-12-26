"""FastAPI inbound adapter (REST, MJPEG preview, WebSocket) depending solely on BoardServicePort."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.ports.inbound import BoardServicePort


class ManualCalibrationPayload(BaseModel):
    corners_norm: list[list[float]] = Field(min_length=4, max_length=4)


class ArucoStartPayload(BaseModel):
    margin: float | None = Field(default=None, ge=0.01, le=0.25)


class ColorSamplePayload(BaseModel):
    x_norm: float = Field(ge=0.0, le=1.0)
    y_norm: float = Field(ge=0.0, le=1.0)


class DemoPointerPayload(BaseModel):
    x: float | None = Field(default=None, ge=0.0, le=1.0)
    y: float | None = Field(default=None, ge=0.0, le=1.0)
    visible: bool | None = None
    drawing: bool | None = None
    auto_animate: bool | None = None


def create_app(engine: BoardServicePort, frontend_dir: Path) -> FastAPI:
    """Build a FastAPI application wired to any BoardServicePort implementation."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        engine.start()
        try:
            yield
        finally:
            engine.stop()

    app = FastAPI(
        title="Interactive Board — Videobeam + Webcam",
        version="0.2.0",
        lifespan=lifespan,
    )

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/state")
    async def get_state() -> dict[str, Any]:
        return engine.get_state()

    @app.patch("/api/settings")
    async def patch_settings(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            updated = engine.update_settings(payload)
            return {"settings": updated.model_dump(), "state": engine.get_state()}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/cameras")
    async def list_cameras() -> dict[str, Any]:
        return {"cameras": engine.get_local_cameras()}

    @app.get("/api/monitors")
    async def list_monitors() -> dict[str, Any]:
        return engine.refresh_monitors()

    @app.get("/api/calibration/marker/{marker_id}.png")
    async def get_aruco_marker(marker_id: int) -> Response:
        if marker_id not in (0, 1, 2, 3):
            raise HTTPException(status_code=404, detail="Solo se admiten marcadores ID 0, 1, 2 y 3")
        png_bytes = engine.get_aruco_marker_png(marker_id)
        return Response(
            content=png_bytes,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.post("/api/calibration/aruco/start")
    async def start_aruco(payload: ArucoStartPayload | None = None) -> dict[str, Any]:
        margin = payload.margin if payload is not None else None
        cal = engine.start_aruco_calibration(margin=margin)
        return {"scanning": True, "calibration": cal.model_dump()}

    @app.post("/api/calibration/aruco/stop")
    async def stop_aruco() -> dict[str, Any]:
        cal = engine.stop_aruco_calibration()
        return {"scanning": False, "calibration": cal.model_dump()}

    @app.post("/api/calibration/manual")
    async def manual_calibration(payload: ManualCalibrationPayload) -> dict[str, Any]:
        try:
            cal = engine.set_manual_calibration(payload.corners_norm)
            return {"calibration": cal.model_dump()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/calibration/reset")
    async def reset_calibration() -> dict[str, Any]:
        cal = engine.reset_calibration()
        return {"calibration": cal.model_dump()}

    @app.post("/api/color/preset/{preset_key}")
    async def apply_color_preset(preset_key: str) -> dict[str, Any]:
        try:
            updated = engine.apply_color_preset(preset_key)
            return {"settings": updated.model_dump()}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/color/sample")
    async def sample_color(payload: ColorSamplePayload) -> dict[str, Any]:
        try:
            sampled = engine.sample_color_at(payload.x_norm, payload.y_norm)
            state = engine.get_state()
            return {"color_range": sampled.model_dump(), "settings": state["settings"]}
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/demo/pointer")
    async def update_demo_pointer(payload: DemoPointerPayload) -> dict[str, Any]:
        return engine.set_demo_pointer(
            x=payload.x,
            y=payload.y,
            visible=payload.visible,
            drawing=payload.drawing,
            auto_animate=payload.auto_animate,
        )

    @app.get("/api/camera/snapshot.jpg")
    async def camera_snapshot() -> Response:
        jpg = engine.get_latest_jpeg()
        if jpg is None:
            raise HTTPException(status_code=503, detail="Aún no hay fotogramas de cámara")
        return Response(content=jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/camera/stream")
    async def camera_stream() -> StreamingResponse:
        async def frame_generator():
            while True:
                jpg = engine.get_latest_jpeg()
                if jpg is not None:
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                    )
                await asyncio.sleep(0.05)

        return StreamingResponse(
            frame_generator(),
            media_type="multipart/x-mixed-replace; boundary=frame",
        )

    @app.websocket("/ws/tracking")
    async def ws_tracking(websocket: WebSocket) -> None:
        await websocket.accept()
        last_seq = -1
        try:
            while True:
                seq, packet = engine.get_latest_packet()
                if seq != last_seq:
                    last_seq = seq
                    await websocket.send_json(packet)
                await asyncio.sleep(0.016)
        except WebSocketDisconnect:
            return
        except Exception:
            return

    if frontend_dir.exists():
        app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")

    @app.get("/")
    async def index():
        index_file = frontend_dir / "index.html"
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="Frontend no encontrado")
        return FileResponse(str(index_file))

    return app
