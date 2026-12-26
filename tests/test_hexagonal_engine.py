"""Pure hexagonal architecture tests: BoardEngine runs with zero OpenCV, MediaPipe, pynput, or disk I/O."""

from backend.application.board_engine import BoardEngine
from backend.domain.models import (
    ArucoDetectionResult,
    BoardSettings,
    CalibrationData,
    CameraInfo,
    HSVColorRange,
    MonitorInfo,
    TrackResult,
)
from backend.domain.smoothing import OneEuroFilter2D


class InMemorySettingsRepo:
    def __init__(self) -> None:
        self.saved = BoardSettings(camera_type="usb", tracking_mode="color")

    def load(self) -> BoardSettings:
        return self.saved.model_copy()

    def save(self, settings: BoardSettings) -> None:
        self.saved = settings.model_copy()


class InMemoryCalibrationRepo:
    def __init__(self) -> None:
        self.saved = CalibrationData()

    def load(self) -> CalibrationData:
        return self.saved.model_copy()

    def save(self, calibration: CalibrationData) -> None:
        self.saved = calibration.model_copy()


class FakeCamera:
    camera_type = "usb"
    camera_index = 0
    is_connected = True
    last_error = None

    def configure(self, **kwargs) -> None:
        self.camera_type = kwargs.get("camera_type", self.camera_type)

    def read(self):
        return True, {"fake_frame": True}

    def release(self) -> None:
        pass

    def enumerate_local(self, skip_index=None) -> list[CameraInfo]:
        return [CameraInfo(index=0, name="FakeCam", available=True)]

    def set_demo_aruco_mode(self, enabled: bool, margin=None) -> None:
        pass

    def set_demo_pointer(self, **kwargs) -> dict:
        return {}

    def get_demo_state(self) -> dict:
        return {"x": 0.5, "y": 0.5, "visible": False, "drawing": False, "auto_animate": False}


class FakeCalibrator:
    def __init__(self) -> None:
        self.data = CalibrationData()

    def set_manual_corners(self, corners_norm):
        self.data = CalibrationData(corners_norm=corners_norm, calibrated=True, method="manual")
        return self.data

    def reset(self):
        self.data = CalibrationData()
        return self.data

    def detect_aruco(self, frame, margin=None):
        return ArucoDetectionResult(
            detected_ids=[0, 1, 2, 3],
            all_found=True,
            board_corners_norm=[[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]],
        )

    def apply_aruco_corners(self, board_corners_norm, margin=None):
        self.data = CalibrationData(corners_norm=board_corners_norm, calibrated=True, method="aruco")
        return self.data

    def camera_to_board(self, cam_x_norm, cam_y_norm):
        return cam_x_norm, cam_y_norm, True

    def draw_overlay(self, frame):
        return frame

    def draw_aruco_markers(self, frame, marker_corners_px):
        return frame

    def generate_marker_png(self, marker_id, size_px=360):
        return b"\x89PNGFAKE"


class FakeHandTracker:
    init_error = None

    def process(self, frame, timestamp_ms, **kwargs):
        return TrackResult()

    def close(self):
        pass


class FakeColorTracker:
    def process(self, frame, color_range, **kwargs):
        return TrackResult(detected=True, source="color", cam_x=0.42, cam_y=0.68, active=True, gesture="draw")

    def sample_hsv_at(self, frame, x_norm, y_norm):
        return HSVColorRange(name="FakeSample")


class FakeMouse:
    def __init__(self) -> None:
        self.updates: list[tuple] = []
        self.released = 0

    def refresh_monitors(self) -> list[MonitorInfo]:
        return [MonitorInfo(0, "FakeMon", 0, 0, 1920, 1080, True)]

    def get_status(self) -> dict:
        return {"available": True, "error": None, "hint": "test", "monitors": []}

    def release_all(self) -> None:
        self.released += 1

    def update(self, u, v, detected, inside_board, active, gesture, target_monitor=0) -> None:
        self.updates.append((u, v, active, gesture, target_monitor))


class FakeEncoder:
    def encode_preview_jpeg(self, frame, max_width=720, quality=72):
        return b"\xff\xd8FAKE"

    def encode_placeholder_jpeg(self, message):
        return b"\xff\xd8PLACEHOLDER"

    def copy_frame(self, frame):
        return dict(frame)

    def frame_dimensions(self, frame):
        return (640, 480)


def test_board_engine_runs_purely_with_in_memory_ports():
    settings_repo = InMemorySettingsRepo()
    cal_repo = InMemoryCalibrationRepo()
    mouse = FakeMouse()

    engine = BoardEngine(
        settings_repo=settings_repo,
        calibration_repo=cal_repo,
        camera=FakeCamera(),
        calibrator=FakeCalibrator(),
        hand_tracker=FakeHandTracker(),
        color_tracker=FakeColorTracker(),
        smoother=OneEuroFilter2D(),
        os_mouse=mouse,
        frame_encoder=FakeEncoder(),
    )

    # 1. Process tracking frame and verify pointer output
    pkt = engine.process_single_frame(now=1.0)
    assert pkt["detected"] is True
    assert pkt["source"] == "color"
    assert abs(pkt["x"] - 0.42) < 1e-4
    assert abs(pkt["y"] - 0.68) < 1e-4
    assert pkt["active"] is True
    assert engine.get_latest_jpeg() == b"\xff\xd8FAKE"

    # 2. Enabling OS mouse mode routes coordinates to OSMousePort
    engine.update_settings({"app_mode": "os_mouse", "os_mouse_enabled": True})
    engine.process_single_frame(now=1.05)
    assert len(mouse.updates) == 1
    assert mouse.updates[0][2] is True
    assert settings_repo.saved.os_mouse_enabled is True

    # 3. ArUco auto-calibration completes after ARUCO_SAMPLES_REQUIRED frames and persists
    engine.start_aruco_calibration()
    for i in range(engine.ARUCO_SAMPLES_REQUIRED):
        cal_pkt = engine.process_single_frame(now=2.0 + i * 0.05)
    assert cal_pkt["aruco"]["completed"] is True
    assert cal_repo.saved.calibrated is True
    assert cal_repo.saved.method == "aruco"
