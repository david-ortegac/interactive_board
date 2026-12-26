"""OpenCV ArUco & perspective homography adapter implementing CalibratorPort."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

from backend.domain.models import ArucoDetectionResult, CalibrationData

ARUCO_DICT_ID = cv2.aruco.DICT_4X4_50
CORNER_MARKER_IDS = (0, 1, 2, 3)

OUTER_CORNER_INDEX = {
    0: 0,
    1: 1,
    2: 2,
    3: 3,
}


def generate_aruco_marker_png(marker_id: int, size_px: int = 320) -> bytes:
    """Generate a crisp PNG image of a single ArUco marker with no extra padding."""
    if marker_id < 0 or marker_id >= 50:
        raise ValueError(f"Unsupported marker ID: {marker_id}")
    dictionary = cv2.aruco.getPredefinedDictionary(ARUCO_DICT_ID)
    img = cv2.aruco.generateImageMarker(dictionary, marker_id, size_px)
    ok, encoded = cv2.imencode(".png", img)
    if not ok:
        raise RuntimeError("Failed to encode ArUco marker PNG")
    return encoded.tobytes()


class ArucoCalibratorAdapter:
    """Maps normalized camera coordinates <-> normalized projected board coordinates."""

    def __init__(self, data: CalibrationData | None = None) -> None:
        self.data = data or CalibrationData()
        self._dictionary = cv2.aruco.getPredefinedDictionary(ARUCO_DICT_ID)
        self._params = cv2.aruco.DetectorParameters()
        self._params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
        self._detector = cv2.aruco.ArucoDetector(self._dictionary, self._params)

        self._homography: np.ndarray | None = None
        self._inv_homography: np.ndarray | None = None
        self._rebuild_homography()

    def _rebuild_homography(self) -> None:
        pts = np.asarray(self.data.corners_norm, dtype=np.float32)
        if pts.shape != (4, 2):
            self._homography = None
            self._inv_homography = None
            return

        dst = np.asarray(
            [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
            dtype=np.float32,
        )
        try:
            H = cv2.getPerspectiveTransform(pts, dst)
            H_inv = cv2.getPerspectiveTransform(dst, pts)
            if np.all(np.isfinite(H)) and np.all(np.isfinite(H_inv)):
                self._homography = H
                self._inv_homography = H_inv
            else:
                self._homography = None
                self._inv_homography = None
        except cv2.error:
            self._homography = None
            self._inv_homography = None

    def set_manual_corners(self, corners_norm: list[list[float]]) -> CalibrationData:
        if len(corners_norm) != 4 or any(len(c) != 2 for c in corners_norm):
            raise ValueError("Expected 4 [x, y] corners")
        clamped = [
            [float(np.clip(c[0], 0.0, 1.0)), float(np.clip(c[1], 0.0, 1.0))]
            for c in corners_norm
        ]
        self.data = CalibrationData(
            corners_norm=clamped,
            calibrated=True,
            method="manual",
            aruco_margin=self.data.aruco_margin,
        )
        self._rebuild_homography()
        return self.data

    def reset(self) -> CalibrationData:
        self.data = CalibrationData(aruco_margin=self.data.aruco_margin)
        self._rebuild_homography()
        return self.data

    def detect_aruco(
        self,
        frame: np.ndarray,
        margin: float | None = None,
    ) -> ArucoDetectionResult:
        h, w = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        corners_list, ids, _ = self._detector.detectMarkers(gray)

        detected_ids: list[int] = []
        marker_corners_px: dict[int, Any] = {}
        outer_points_norm: dict[int, tuple[float, float]] = {}

        if ids is not None:
            for raw_corners, raw_id in zip(corners_list, ids.flatten()):
                mid = int(raw_id)
                if mid not in OUTER_CORNER_INDEX:
                    continue
                pts = raw_corners.reshape(4, 2)
                detected_ids.append(mid)
                marker_corners_px[mid] = pts
                outer_pt = pts[OUTER_CORNER_INDEX[mid]]
                outer_points_norm[mid] = (float(outer_pt[0] / w), float(outer_pt[1] / h))

        detected_ids.sort()
        all_found = all(mid in outer_points_norm for mid in CORNER_MARKER_IDS)
        board_corners_norm: list[list[float]] | None = None

        if all_found:
            m = float(margin if margin is not None else self.data.aruco_margin)
            src_inset = np.asarray(
                [outer_points_norm[mid] for mid in CORNER_MARKER_IDS],
                dtype=np.float32,
            )
            dst_inset = np.asarray(
                [
                    [m, m],
                    [1.0 - m, m],
                    [1.0 - m, 1.0 - m],
                    [m, 1.0 - m],
                ],
                dtype=np.float32,
            )
            try:
                H_inset = cv2.getPerspectiveTransform(src_inset, dst_inset)
                H_inv = np.linalg.inv(H_inset)
                full_board = np.asarray(
                    [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]],
                    dtype=np.float32,
                )
                projected_full = cv2.perspectiveTransform(full_board, H_inv)[0]
                if np.all(np.isfinite(projected_full)):
                    board_corners_norm = [
                        [float(pt[0]), float(pt[1])] for pt in projected_full
                    ]
            except (cv2.error, np.linalg.LinAlgError):
                board_corners_norm = None

        return ArucoDetectionResult(
            detected_ids=detected_ids,
            marker_corners_px=marker_corners_px,
            outer_points_norm=outer_points_norm,
            all_found=all_found and board_corners_norm is not None,
            board_corners_norm=board_corners_norm,
        )

    def apply_aruco_corners(
        self,
        board_corners_norm: list[list[float]],
        margin: float | None = None,
    ) -> CalibrationData:
        self.data = CalibrationData(
            corners_norm=[[float(c[0]), float(c[1])] for c in board_corners_norm],
            calibrated=True,
            method="aruco",
            aruco_margin=float(margin if margin is not None else self.data.aruco_margin),
        )
        self._rebuild_homography()
        return self.data

    def camera_to_board(self, cam_x_norm: float, cam_y_norm: float) -> tuple[float, float, bool]:
        if self._homography is None or not self.data.calibrated:
            inside = 0.0 <= cam_x_norm <= 1.0 and 0.0 <= cam_y_norm <= 1.0
            return float(np.clip(cam_x_norm, 0.0, 1.0)), float(np.clip(cam_y_norm, 0.0, 1.0)), inside

        pt = np.asarray([[[cam_x_norm, cam_y_norm]]], dtype=np.float32)
        mapped = cv2.perspectiveTransform(pt, self._homography)[0][0]
        u, v = float(mapped[0]), float(mapped[1])
        inside = -0.02 <= u <= 1.02 and -0.02 <= v <= 1.02
        return float(np.clip(u, 0.0, 1.0)), float(np.clip(v, 0.0, 1.0)), inside

    def draw_aruco_markers(self, frame: np.ndarray, marker_corners_px: dict[int, Any]) -> np.ndarray:
        for mid, pts in marker_corners_px.items():
            poly = np.asarray(pts, dtype=np.int32)
            cv2.polylines(frame, [poly], True, (80, 240, 130), 2, cv2.LINE_AA)
            c = poly.mean(axis=0).astype(int)
            cv2.putText(
                frame,
                f"ID {mid}",
                (int(c[0]) - 18, int(c[1]) + 6),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (80, 240, 130),
                2,
                cv2.LINE_AA,
            )
        return frame

    def draw_overlay(self, frame: np.ndarray) -> np.ndarray:
        h, w = frame.shape[:2]
        pts = np.asarray(
            [[int(c[0] * w), int(c[1] * h)] for c in self.data.corners_norm],
            dtype=np.int32,
        )
        color = (82, 230, 145) if self.data.calibrated else (75, 195, 255)
        cv2.polylines(frame, [pts], isClosed=True, color=color, thickness=2, lineType=cv2.LINE_AA)
        labels = ("TL", "TR", "BR", "BL")
        for (px, py), label in zip(pts, labels):
            cv2.circle(frame, (int(px), int(py)), 6, color, -1, lineType=cv2.LINE_AA)
            cv2.putText(
                frame,
                label,
                (int(px) + 8, int(py) - 6),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                1,
                cv2.LINE_AA,
            )
        return frame

    def generate_marker_png(self, marker_id: int, size_px: int = 360) -> bytes:
        return generate_aruco_marker_png(marker_id, size_px=size_px)
