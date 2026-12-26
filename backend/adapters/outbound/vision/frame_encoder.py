"""OpenCV JPEG frame encoder adapter implementing FrameEncoderPort."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


class OpenCVJpegEncoderAdapter:
    """Encodes OpenCV BGR frames and status placeholders to JPEG bytes."""

    def encode_preview_jpeg(self, frame: Any, max_width: int = 720, quality: int = 72) -> bytes | None:
        if frame is None:
            return None
        h, w = frame.shape[:2]
        if w > max_width:
            scale = float(max_width) / w
            resized = cv2.resize(frame, (max_width, int(h * scale)), interpolation=cv2.INTER_AREA)
        else:
            resized = frame
        ok, buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        return buf.tobytes() if ok else None

    def encode_placeholder_jpeg(self, message: str) -> bytes | None:
        placeholder = np.full((360, 640, 3), (20, 22, 28), dtype=np.uint8)
        cv2.putText(
            placeholder,
            message[:68],
            (24, 185),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (120, 145, 255),
            1,
            cv2.LINE_AA,
        )
        ok, buf = cv2.imencode(".jpg", placeholder, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
        return buf.tobytes() if ok else None

    def copy_frame(self, frame: Any) -> Any:
        return None if frame is None else frame.copy()

    def frame_dimensions(self, frame: Any) -> tuple[int, int] | None:
        if frame is None or not hasattr(frame, "shape"):
            return None
        h, w = frame.shape[:2]
        return int(w), int(h)
