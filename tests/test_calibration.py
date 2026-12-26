"""Tests for ArUco detection and perspective homography outbound adapter."""

import numpy as np

from backend.adapters.outbound.vision.calibrator_aruco import (
    ArucoCalibratorAdapter,
    generate_aruco_marker_png,
)
from backend.adapters.outbound.vision.camera_opencv import DemoCameraSimulator


def test_generate_aruco_marker_png_produces_valid_png():
    png = generate_aruco_marker_png(0, size_px=200)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(png) > 400


def test_aruco_auto_calibration_recovers_tilted_board_homography():
    sim = DemoCameraSimulator(width=960, height=540)
    sim.show_aruco_pattern = True
    sim.aruco_margin = 0.04
    ok, frame = sim.read()
    assert ok

    calibrator = ArucoCalibratorAdapter()
    result = calibrator.detect_aruco(frame, margin=0.04)

    assert result.all_found is True
    assert result.detected_ids == [0, 1, 2, 3]
    assert result.board_corners_norm is not None

    recovered = np.asarray(result.board_corners_norm, dtype=np.float32)
    diff = np.abs(recovered - sim.true_board_corners_norm)
    assert float(diff.max()) < 0.015

    calibrator.apply_aruco_corners(result.board_corners_norm, margin=0.04)
    center_cam = sim.true_board_corners_norm.mean(axis=0)
    u, v, inside = calibrator.camera_to_board(float(center_cam[0]), float(center_cam[1]))
    assert inside is True
    assert 0.45 <= u <= 0.55
    assert 0.45 <= v <= 0.55
