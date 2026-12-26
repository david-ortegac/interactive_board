"""Composition Root: wires concrete outbound & inbound adapters into the application core."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI

from backend.adapters.inbound.http_api import create_app
from backend.adapters.outbound.os_control.pynput_mouse import PynputMouseAdapter
from backend.adapters.outbound.persistence.json_store import (
    JsonCalibrationRepository,
    JsonSettingsRepository,
)
from backend.adapters.outbound.vision.calibrator_aruco import ArucoCalibratorAdapter
from backend.adapters.outbound.vision.camera_opencv import OpenCVCameraAdapter
from backend.adapters.outbound.vision.frame_encoder import OpenCVJpegEncoderAdapter
from backend.adapters.outbound.vision.trackers_vision import (
    MediaPipeHandTrackerAdapter,
    OpenCVColorTrackerAdapter,
)
from backend.application.board_engine import BoardEngine
from backend.domain.smoothing import OneEuroFilter2D

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT_DIR / "config"
MODELS_DIR = ROOT_DIR / "models"
FRONTEND_DIR = ROOT_DIR / "frontend"


def create_board_engine(
    config_dir: Path = CONFIG_DIR,
    models_dir: Path = MODELS_DIR,
) -> BoardEngine:
    """Instantiate BoardEngine with all concrete production adapters."""
    settings_repo = JsonSettingsRepository(config_dir / "settings.json")
    calibration_repo = JsonCalibrationRepository(config_dir / "calibration.json")

    settings = settings_repo.load()
    calibration = calibration_repo.load()

    return BoardEngine(
        settings_repo=settings_repo,
        calibration_repo=calibration_repo,
        camera=OpenCVCameraAdapter(),
        calibrator=ArucoCalibratorAdapter(calibration),
        hand_tracker=MediaPipeHandTrackerAdapter(
            model_path=models_dir / "hand_landmarker.task",
            min_confidence=settings.hand_min_confidence,
        ),
        color_tracker=OpenCVColorTrackerAdapter(),
        smoother=OneEuroFilter2D(
            min_cutoff=settings.smoothing_min_cutoff,
            beta=settings.smoothing_beta,
        ),
        os_mouse=PynputMouseAdapter(),
        frame_encoder=OpenCVJpegEncoderAdapter(),
    )


def create_application(
    config_dir: Path = CONFIG_DIR,
    models_dir: Path = MODELS_DIR,
    frontend_dir: Path = FRONTEND_DIR,
) -> FastAPI:
    """Build the complete FastAPI application wired via the Composition Root."""
    engine = create_board_engine(config_dir=config_dir, models_dir=models_dir)
    return create_app(engine=engine, frontend_dir=frontend_dir)
