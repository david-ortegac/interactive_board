"""Tests for OpenCV HSV color marker outbound adapter."""

import cv2
import numpy as np

from backend.adapters.outbound.vision.trackers_vision import OpenCVColorTrackerAdapter
from backend.domain.models import COLOR_PRESETS


def test_color_marker_tracker_finds_bright_green_dot():
    frame = np.full((480, 640, 3), (240, 240, 240), dtype=np.uint8)
    cv2.circle(frame, (480, 120), 18, (40, 245, 65), -1)

    tracker = OpenCVColorTrackerAdapter()
    res = tracker.process(frame, COLOR_PRESETS["neon_green"], min_area=80)

    assert res.detected is True
    assert res.source == "color"
    assert abs(res.cam_x - 0.75) < 0.02
    assert abs(res.cam_y - 0.25) < 0.02
    assert res.active is True


def test_color_eyedropper_samples_custom_color_and_tracks_it():
    frame = np.full((480, 640, 3), (30, 30, 35), dtype=np.uint8)
    cv2.circle(frame, (160, 360), 22, (240, 210, 20), -1)

    tracker = OpenCVColorTrackerAdapter()
    sampled = tracker.sample_hsv_at(frame, 0.25, 0.75)
    res = tracker.process(frame, sampled, min_area=80)

    assert res.detected is True
    assert abs(res.cam_x - 0.25) < 0.02
    assert abs(res.cam_y - 0.75) < 0.02
