"""OpenCV USB/IP camera + Demo simulator adapter implementing CameraPort."""

from __future__ import annotations

import math
import platform
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.adapters.outbound.vision.calibrator_aruco import ARUCO_DICT_ID, CORNER_MARKER_IDS
from backend.domain.models import CameraInfo


def _preferred_cv_backend() -> int | None:
    system = platform.system().lower()
    if system == "windows":
        return cv2.CAP_DSHOW
    if system == "linux":
        return cv2.CAP_V4L2
    if system == "darwin":
        return cv2.CAP_AVFOUNDATION
    return None


def _open_usb_capture(index: int) -> cv2.VideoCapture:
    system = platform.system().lower()
    if system == "linux":
        if not Path(f"/dev/video{index}").exists():
            return cv2.VideoCapture()
        return cv2.VideoCapture(index, cv2.CAP_V4L2)

    backend = _preferred_cv_backend()
    if backend is not None:
        cap = cv2.VideoCapture(index, backend)
        if cap.isOpened():
            return cap
        cap.release()
    return cv2.VideoCapture(index)


def enumerate_local_cameras(max_index: int = 8, skip_index: int | None = None) -> list[CameraInfo]:
    cameras: list[CameraInfo] = []
    system = platform.system().lower()
    for idx in range(max_index):
        if skip_index is not None and idx == skip_index:
            continue
        if system == "linux" and not Path(f"/dev/video{idx}").exists():
            continue
        cap = _open_usb_capture(idx)
        try:
            if cap.isOpened():
                ok, frame = cap.read()
                if ok and frame is not None and frame.size > 0:
                    h, w = frame.shape[:2]
                    cameras.append(
                        CameraInfo(
                            index=idx,
                            name=f"Cámara #{idx} ({w}x{h})",
                            available=True,
                        )
                    )
        finally:
            cap.release()
    return cameras


class DemoCameraSimulator:
    """Generates a realistic keystone-tilted projector-on-wall camera feed for testing without hardware."""

    def __init__(self, width: int = 960, height: int = 540) -> None:
        self.width = width
        self.height = height
        self._start_time = time.monotonic()

        self.true_board_corners_norm = np.asarray(
            [
                [0.14, 0.12],
                [0.88, 0.08],
                [0.84, 0.91],
                [0.10, 0.86],
            ],
            dtype=np.float32,
        )
        self._src_board = np.asarray(
            [[0.0, 0.0], [width, 0.0], [width, height], [0.0, height]],
            dtype=np.float32,
        )
        dst_px = self.true_board_corners_norm * np.asarray([width, height], dtype=np.float32)
        self._warp_matrix = cv2.getPerspectiveTransform(self._src_board, dst_px)

        dictionary = cv2.aruco.getPredefinedDictionary(ARUCO_DICT_ID)
        self._markers = {
            mid: cv2.cvtColor(
                cv2.aruco.generateImageMarker(dictionary, mid, 160),
                cv2.COLOR_GRAY2BGR,
            )
            for mid in CORNER_MARKER_IDS
        }

        self.auto_animate: bool = False
        self.virtual_x: float = 0.5
        self.virtual_y: float = 0.5
        self.virtual_visible: bool = True
        self.virtual_drawing: bool = False
        self.show_aruco_pattern: bool = False
        self.aruco_margin: float = 0.04

    def set_virtual_pointer(
        self,
        x: float | None = None,
        y: float | None = None,
        visible: bool | None = None,
        drawing: bool | None = None,
        auto_animate: bool | None = None,
    ) -> None:
        if x is not None:
            self.virtual_x = float(np.clip(x, 0.0, 1.0))
        if y is not None:
            self.virtual_y = float(np.clip(y, 0.0, 1.0))
        if visible is not None:
            self.virtual_visible = bool(visible)
        if drawing is not None:
            self.virtual_drawing = bool(drawing)
        if auto_animate is not None:
            self.auto_animate = bool(auto_animate)

    def read(self) -> tuple[bool, np.ndarray]:
        w, h = self.width, self.height

        wall = np.full((h, w, 3), (26, 28, 34), dtype=np.uint8)
        cv2.putText(
            wall,
            "SIMULADOR CAMARA + VIDEOBEAM",
            (18, 28),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (95, 105, 125),
            1,
            cv2.LINE_AA,
        )

        screen = np.full((h, w, 3), (244, 246, 250), dtype=np.uint8)

        if self.show_aruco_pattern:
            mx = int(round(self.aruco_margin * w))
            my = int(round(self.aruco_margin * h))
            ms = int(round(min(w, h) * 0.16))
            positions = {
                0: (mx, my),
                1: (w - mx - ms, my),
                2: (w - mx - ms, h - my - ms),
                3: (mx, h - my - ms),
            }
            for mid, (px, py) in positions.items():
                resized = cv2.resize(self._markers[mid], (ms, ms), interpolation=cv2.INTER_NEAREST)
                screen[py : py + ms, px : px + ms] = resized
            cv2.putText(
                screen,
                "PATRON ARUCO PROYECTADO",
                (w // 2 - 190, h // 2),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (60, 70, 90),
                2,
                cv2.LINE_AA,
            )
        else:
            for gx in range(0, w, 64):
                cv2.line(screen, (gx, 0), (gx, h), (228, 232, 240), 1)
            for gy in range(0, h, 64):
                cv2.line(screen, (0, gy), (w, gy), (228, 232, 240), 1)

            if self.auto_animate:
                t = time.monotonic() - self._start_time
                px_norm = 0.5 + 0.34 * math.sin(t * 1.1)
                py_norm = 0.5 + 0.28 * math.sin(t * 2.2)
                visible = True
            else:
                px_norm = self.virtual_x
                py_norm = self.virtual_y
                visible = self.virtual_visible

            if visible:
                cx = int(px_norm * w)
                cy = int(py_norm * h)
                radius = 18 if (self.virtual_drawing or self.auto_animate) else 13
                cv2.circle(screen, (cx, cy), radius, (40, 245, 65), -1, lineType=cv2.LINE_AA)
                cv2.circle(screen, (cx, cy), radius + 2, (20, 140, 35), 2, lineType=cv2.LINE_AA)

        warped = cv2.warpPerspective(screen, self._warp_matrix, (w, h))
        mask = np.zeros((h, w), dtype=np.uint8)
        poly = (self.true_board_corners_norm * np.asarray([w, h], dtype=np.float32)).astype(np.int32)
        cv2.fillConvexPoly(mask, poly, 255)
        frame = np.where(mask[:, :, None] > 0, warped, wall)
        return True, frame


class OpenCVCameraAdapter:
    """Thread-safe camera adapter supporting Demo simulator, USB webcam, and IP/RTSP URLs."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.camera_type: str = "demo"
        self.camera_index: int = 0
        self.camera_url: str = ""
        self.width: int = 1280
        self.height: int = 720
        self.flip_horizontal: bool = False
        self.flip_vertical: bool = False

        self.demo = DemoCameraSimulator()
        self._cap: cv2.VideoCapture | None = None
        self.last_error: str | None = None
        self.is_connected: bool = True

    def configure(
        self,
        camera_type: str,
        camera_index: int = 0,
        camera_url: str = "",
        width: int = 1280,
        height: int = 720,
        flip_horizontal: bool = False,
        flip_vertical: bool = False,
    ) -> None:
        with self._lock:
            needs_reopen = (
                camera_type != self.camera_type
                or (camera_type == "usb" and (camera_index != self.camera_index or not self.is_connected))
                or (camera_type == "ip" and (camera_url.strip() != self.camera_url or not self.is_connected))
                or width != self.width
                or height != self.height
            )
            self.camera_type = camera_type
            self.camera_index = camera_index
            self.camera_url = camera_url.strip()
            self.width = width
            self.height = height
            self.flip_horizontal = flip_horizontal
            self.flip_vertical = flip_vertical

            if needs_reopen:
                self.reopen()

    def reopen(self) -> None:
        with self._lock:
            self.release()
            self.last_error = None

            if self.camera_type == "demo":
                self.is_connected = True
                return

            if self.camera_type == "usb":
                cap = _open_usb_capture(self.camera_index)
                if not cap.isOpened():
                    cap.release()
                    self.last_error = f"No se pudo abrir la cámara USB #{self.camera_index}"
                    self.is_connected = False
                    return
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                ok, test_frame = cap.read()
                if not ok or test_frame is None or test_frame.size == 0:
                    cap.release()
                    self.last_error = (
                        f"La cámara #{self.camera_index} no entrega video "
                        "(puede ser un nodo de metadatos). Prueba con Cámara #0 o pulsa Detectar."
                    )
                    self.is_connected = False
                    return
                self._cap = cap
                self.is_connected = True
                return

            if self.camera_type == "ip":
                if not self.camera_url:
                    self.last_error = "Ingresa una URL de cámara IP (ej. http://192.168.1.50:8080/video)"
                    self.is_connected = False
                    return
                cap = cv2.VideoCapture(self.camera_url)
                if not cap.isOpened():
                    self.last_error = f"No se pudo conectar a la cámara IP: {self.camera_url}"
                    self.is_connected = False
                    cap.release()
                    return
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                self._cap = cap
                self.is_connected = True

    def read(self) -> tuple[bool, np.ndarray | None]:
        with self._lock:
            if self.camera_type == "demo":
                ok, frame = self.demo.read()
            elif self._cap is not None and self._cap.isOpened():
                ok, frame = self._cap.read()
                if not ok or frame is None or frame.size == 0:
                    self.last_error = "Se perdió la señal de la cámara"
                    self.is_connected = False
                    return False, None
                self.last_error = None
                self.is_connected = True
            else:
                return False, None

            if ok and frame is not None:
                if self.flip_horizontal and self.flip_vertical:
                    frame = cv2.flip(frame, -1)
                elif self.flip_horizontal:
                    frame = cv2.flip(frame, 1)
                elif self.flip_vertical:
                    frame = cv2.flip(frame, 0)
            return ok, frame

    def release(self) -> None:
        with self._lock:
            if self._cap is not None:
                self._cap.release()
                self._cap = None

    def enumerate_local(self, skip_index: int | None = None) -> list[CameraInfo]:
        return enumerate_local_cameras(skip_index=skip_index)

    def set_demo_aruco_mode(self, enabled: bool, margin: float | None = None) -> None:
        with self._lock:
            self.demo.show_aruco_pattern = bool(enabled)
            if margin is not None:
                self.demo.aruco_margin = float(margin)

    def set_demo_pointer(
        self,
        x: float | None = None,
        y: float | None = None,
        visible: bool | None = None,
        drawing: bool | None = None,
        auto_animate: bool | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            self.demo.set_virtual_pointer(
                x=x, y=y, visible=visible, drawing=drawing, auto_animate=auto_animate
            )
            return self.get_demo_state()

    def get_demo_state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "x": self.demo.virtual_x,
                "y": self.demo.virtual_y,
                "visible": self.demo.virtual_visible,
                "drawing": self.demo.virtual_drawing,
                "auto_animate": self.demo.auto_animate,
            }
