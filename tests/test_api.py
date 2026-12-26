"""Integration tests for FastAPI inbound adapter using an isolated temporary config dir."""

import time

from fastapi.testclient import TestClient

from backend.composition_root import create_application


def test_api_health_state_markers_and_websocket(tmp_path):
    app = create_application(config_dir=tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/health").json() == {"status": "ok"}

        root = client.get("/")
        assert root.status_code == 200
        assert "Tablero Interactivo" in root.text

        state = client.get("/api/state").json()
        assert "settings" in state
        assert "calibration" in state
        assert "color_presets" in state
        assert "os_mouse" in state

        m0 = client.get("/api/calibration/marker/0.png")
        assert m0.status_code == 200
        assert m0.headers["content-type"] == "image/png"

        cal_res = client.post(
            "/api/calibration/manual",
            json={"corners_norm": [[0.14, 0.12], [0.88, 0.08], [0.84, 0.91], [0.10, 0.86]]},
        )
        assert cal_res.status_code == 200
        assert cal_res.json()["calibration"]["calibrated"] is True

        time.sleep(0.15)
        snap = client.get("/api/camera/snapshot.jpg")
        assert snap.status_code == 200
        assert snap.content[:2] == b"\xff\xd8"

        with client.websocket_connect("/ws/tracking") as ws:
            pkt = ws.receive_json()
            assert pkt["type"] == "tracking"
            assert "fps" in pkt
            assert "aruco" in pkt
