"""MediaPipe HandTracker & OpenCV ColorMarkerTracker adapters implementing HandTrackerPort & ColorTrackerPort."""

from __future__ import annotations

import math
import urllib.request
from pathlib import Path
from typing import Literal

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

from backend.domain.models import HSVColorRange, TrackResult

HAND_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task"
)


def ensure_hand_model(path: Path) -> Path:
    if path.exists() and path.stat().st_size > 100_000:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    urllib.request.urlretrieve(HAND_MODEL_URL, tmp_path)
    tmp_path.replace(path)
    return path


class MediaPipeHandTrackerAdapter:
    """MediaPipe HandLandmarker tracker implementing HandTrackerPort."""

    def __init__(self, model_path: Path, min_confidence: float = 0.5) -> None:
        self._model_path = model_path
        self._min_confidence = min_confidence
        self._landmarker: vision.HandLandmarker | None = None
        self._last_timestamp_ms: int = 0
        self._pinching: bool = False
        self._init_error: str | None = None
        self._connections = list(vision.HandLandmarksConnections.HAND_CONNECTIONS)

    @property
    def init_error(self) -> str | None:
        return self._init_error

    def _ensure_loaded(self) -> bool:
        if self._landmarker is not None:
            return True
        if self._init_error is not None:
            return False
        try:
            model_path = ensure_hand_model(self._model_path)
            options = vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(model_path)),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=1,
                min_hand_detection_confidence=self._min_confidence,
                min_hand_presence_confidence=self._min_confidence,
                min_tracking_confidence=self._min_confidence,
            )
            self._landmarker = vision.HandLandmarker.create_from_options(options)
            return True
        except Exception as exc:
            self._init_error = f"Error inicializando MediaPipe Hands: {exc}"
            return False

    def close(self) -> None:
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None

    @staticmethod
    def _dist(a, b) -> float:
        return math.hypot(a.x - b.x, a.y - b.y)

    @classmethod
    def _finger_extended(cls, lm, tip_idx: int, pip_idx: int, mcp_idx: int) -> bool:
        wrist = lm[0]
        tip_d = cls._dist(lm[tip_idx], wrist)
        pip_d = cls._dist(lm[pip_idx], wrist)
        mcp_d = cls._dist(lm[mcp_idx], wrist)
        return tip_d > pip_d * 1.15 and tip_d > mcp_d * 1.25

    def process(
        self,
        frame: np.ndarray,
        timestamp_ms: int,
        write_gesture: str = "index_finger",
        pinch_threshold: float = 0.34,
        pinch_hysteresis: float = 0.07,
        open_palm_erases: bool = True,
        draw_debug: np.ndarray | None = None,
    ) -> TrackResult:
        if not self._ensure_loaded() or self._landmarker is None:
            return TrackResult()

        if timestamp_ms <= self._last_timestamp_ms:
            timestamp_ms = self._last_timestamp_ms + 1
        self._last_timestamp_ms = timestamp_ms

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        result = self._landmarker.detect_for_video(mp_image, timestamp_ms)

        if not result.hand_landmarks:
            self._pinching = False
            return TrackResult()

        lm = result.hand_landmarks[0]
        thumb_tip = lm[4]
        index_tip = lm[8]
        wrist = lm[0]
        middle_mcp = lm[9]

        palm_size = max(self._dist(wrist, middle_mcp), 1e-4)
        pinch_ratio = self._dist(thumb_tip, index_tip) / palm_size

        index_up = self._finger_extended(lm, 8, 6, 5)
        middle_up = self._finger_extended(lm, 12, 10, 9)
        ring_up = self._finger_extended(lm, 16, 14, 13)
        pinky_up = self._finger_extended(lm, 20, 18, 17)

        gesture: Literal["none", "hover", "draw", "erase", "secondary"]
        if write_gesture == "index_finger":
            # Natural handwriting mode: 1 finger (index) = write, 2 fingers = move/hover, open palm = erase, fist = pause
            self._pinching = False
            if open_palm_erases and index_up and middle_up and ring_up and pinky_up:
                px = (wrist.x + middle_mcp.x) * 0.5
                py = (wrist.y + middle_mcp.y) * 0.5
                gesture = "erase"
                active = True
            elif index_up and not middle_up and not ring_up:
                px = index_tip.x
                py = index_tip.y
                gesture = "draw"
                active = True
            else:
                px = index_tip.x
                py = index_tip.y
                gesture = "hover"
                active = False
        else:
            # Pinch mode: thumb+index pinch = write, index = hover, 2 fingers = laser/right-click, open palm = erase
            if self._pinching:
                if pinch_ratio > (pinch_threshold + pinch_hysteresis):
                    self._pinching = False
            else:
                if pinch_ratio < pinch_threshold:
                    self._pinching = True

            if self._pinching:
                px = (thumb_tip.x + index_tip.x) * 0.5
                py = (thumb_tip.y + index_tip.y) * 0.5
                gesture = "draw"
                active = True
            elif open_palm_erases and index_up and middle_up and ring_up and pinky_up:
                px = (wrist.x + middle_mcp.x) * 0.5
                py = (wrist.y + middle_mcp.y) * 0.5
                gesture = "erase"
                active = True
            elif index_up and middle_up and not ring_up and not pinky_up:
                px = index_tip.x
                py = index_tip.y
                gesture = "secondary"
                active = False
            else:
                px = index_tip.x
                py = index_tip.y
                gesture = "hover"
                active = False

        confidence = 0.9
        if result.handedness and result.handedness[0]:
            confidence = float(result.handedness[0][0].score)

        if draw_debug is not None:
            self._draw_skeleton(draw_debug, lm, px, py, gesture, pinch_ratio)

        return TrackResult(
            detected=True,
            source="hand",
            cam_x=float(np.clip(px, 0.0, 1.0)),
            cam_y=float(np.clip(py, 0.0, 1.0)),
            active=active,
            gesture=gesture,
            confidence=confidence,
            pinch_ratio=round(pinch_ratio, 3),
        )

    def _draw_skeleton(
        self,
        frame: np.ndarray,
        lm,
        px: float,
        py: float,
        gesture: str,
        pinch_ratio: float,
    ) -> None:
        h, w = frame.shape[:2]
        for conn in self._connections:
            p1 = (int(lm[conn.start].x * w), int(lm[conn.start].y * h))
            p2 = (int(lm[conn.end].x * w), int(lm[conn.end].y * h))
            cv2.line(frame, p1, p2, (200, 215, 235), 2, lineType=cv2.LINE_AA)
        for pt in lm:
            cv2.circle(frame, (int(pt.x * w), int(pt.y * h)), 3, (255, 255, 255), -1)

        color_map = {
            "draw": (80, 240, 120),
            "erase": (80, 130, 255),
            "secondary": (255, 195, 65),
            "hover": (245, 220, 90),
        }
        c = color_map.get(gesture, (255, 255, 255))
        cx, cy = int(px * w), int(py * h)
        cv2.circle(frame, (cx, cy), 10, c, 2, lineType=cv2.LINE_AA)
        cv2.putText(
            frame,
            f"HAND:{gesture.upper()} ({pinch_ratio:.2f})",
            (max(8, cx - 60), max(22, cy - 16)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            c,
            2,
            cv2.LINE_AA,
        )


class OpenCVColorTrackerAdapter:
    """OpenCV HSV color segmentation tracker implementing ColorTrackerPort."""

    def __init__(self) -> None:
        self._kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))

    @staticmethod
    def build_mask(hsv_frame: np.ndarray, color_range: HSVColorRange) -> np.ndarray:
        lower1 = np.array([color_range.h_min, color_range.s_min, color_range.v_min], dtype=np.uint8)
        upper1 = np.array([color_range.h_max, color_range.s_max, color_range.v_max], dtype=np.uint8)
        mask = cv2.inRange(hsv_frame, lower1, upper1)

        if color_range.h_min2 is not None and color_range.h_max2 is not None:
            lower2 = np.array([color_range.h_min2, color_range.s_min, color_range.v_min], dtype=np.uint8)
            upper2 = np.array([color_range.h_max2, color_range.s_max, color_range.v_max], dtype=np.uint8)
            mask = cv2.bitwise_or(mask, cv2.inRange(hsv_frame, lower2, upper2))
        return mask

    def process(
        self,
        frame: np.ndarray,
        color_range: HSVColorRange,
        min_area: int = 120,
        max_area: int = 80000,
        draws_automatically: bool = True,
        draw_debug: np.ndarray | None = None,
    ) -> TrackResult:
        h, w = frame.shape[:2]
        blurred = cv2.GaussianBlur(frame, (5, 5), 0)
        hsv = cv2.cvtColor(blurred, cv2.COLOR_BGR2HSV)
        mask = self.build_mask(hsv, color_range)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self._kernel, iterations=1)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self._kernel, iterations=2)

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return TrackResult()

        best_contour = None
        best_area = 0.0
        for contour in contours:
            area = cv2.contourArea(contour)
            if min_area <= area <= max_area and area > best_area:
                best_area = area
                best_contour = contour

        if best_contour is None:
            return TrackResult()

        moments = cv2.moments(best_contour)
        if moments["m00"] <= 1e-6:
            return TrackResult()

        cx = moments["m10"] / moments["m00"]
        cy = moments["m01"] / moments["m00"]

        if draw_debug is not None:
            (ex, ey), radius = cv2.minEnclosingCircle(best_contour)
            cv2.circle(
                draw_debug,
                (int(ex), int(ey)),
                max(8, int(radius)),
                (70, 255, 130),
                2,
                lineType=cv2.LINE_AA,
            )
            cv2.circle(draw_debug, (int(cx), int(cy)), 4, (255, 255, 255), -1)
            cv2.putText(
                draw_debug,
                f"COLOR ({int(best_area)}px)",
                (max(8, int(cx) - 45), max(22, int(ey - radius) - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (70, 255, 130),
                2,
                cv2.LINE_AA,
            )

        confidence = float(min(1.0, best_area / max(min_area * 4, 1)))
        return TrackResult(
            detected=True,
            source="color",
            cam_x=float(np.clip(cx / w, 0.0, 1.0)),
            cam_y=float(np.clip(cy / h, 0.0, 1.0)),
            active=draws_automatically,
            gesture="draw" if draws_automatically else "hover",
            confidence=confidence,
            area_px=round(best_area, 1),
        )

    @staticmethod
    def sample_hsv_at(
        frame: np.ndarray,
        x_norm: float,
        y_norm: float,
        radius_px: int = 8,
        hue_margin: int = 16,
        sat_margin: int = 60,
        val_margin: int = 65,
    ) -> HSVColorRange:
        h, w = frame.shape[:2]
        cx = int(np.clip(x_norm, 0.0, 1.0) * (w - 1))
        cy = int(np.clip(y_norm, 0.0, 1.0) * (h - 1))

        x0, x1 = max(0, cx - radius_px), min(w, cx + radius_px + 1)
        y0, y1 = max(0, cy - radius_px), min(h, cy + radius_px + 1)
        patch = frame[y0:y1, x0:x1]
        hsv_patch = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)

        med_h = int(np.median(hsv_patch[:, :, 0]))
        med_s = int(np.median(hsv_patch[:, :, 1]))
        med_v = int(np.median(hsv_patch[:, :, 2]))

        s_min = max(40, med_s - sat_margin)
        v_min = max(40, med_v - val_margin)
        s_max = 255
        v_max = 255

        h_low = med_h - hue_margin
        h_high = med_h + hue_margin
        if h_low < 0:
            return HSVColorRange(
                name=f"Personalizado (H={med_h})",
                h_min=0,
                h_max=min(179, h_high),
                h_min2=max(0, 180 + h_low),
                h_max2=179,
                s_min=s_min,
                s_max=s_max,
                v_min=v_min,
                v_max=v_max,
            )
        if h_high > 179:
            return HSVColorRange(
                name=f"Personalizado (H={med_h})",
                h_min=max(0, h_low),
                h_max=179,
                h_min2=0,
                h_max2=min(179, h_high - 180),
                s_min=s_min,
                s_max=s_max,
                v_min=v_min,
                v_max=v_max,
            )
        return HSVColorRange(
            name=f"Personalizado (H={med_h})",
            h_min=h_low,
            h_max=h_high,
            s_min=s_min,
            s_max=s_max,
            v_min=v_min,
            v_max=v_max,
        )
