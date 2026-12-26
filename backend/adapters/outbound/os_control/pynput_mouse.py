"""pynput + screeninfo multi-monitor OS mouse adapter implementing OSMousePort."""

from __future__ import annotations

import os
import platform
import time
from dataclasses import asdict

from backend.domain.models import MonitorInfo


def list_monitors() -> list[MonitorInfo]:
    monitors: list[MonitorInfo] = []
    try:
        from screeninfo import get_monitors

        for idx, mon in enumerate(get_monitors()):
            monitors.append(
                MonitorInfo(
                    index=idx,
                    name=mon.name or f"Pantalla #{idx + 1}",
                    x=int(mon.x),
                    y=int(mon.y),
                    width=int(mon.width),
                    height=int(mon.height),
                    is_primary=bool(getattr(mon, "is_primary", idx == 0)),
                )
            )
    except Exception:
        pass

    if not monitors:
        monitors.append(
            MonitorInfo(
                index=0,
                name="Pantalla principal (predeterminada)",
                x=0,
                y=0,
                width=1920,
                height=1080,
                is_primary=True,
            )
        )
    return monitors


class PynputMouseAdapter:
    """Maps normalized board coordinates (u, v) to OS cursor events on a chosen monitor."""

    def __init__(self) -> None:
        self._controller = None
        self._button_cls = None
        self._available = False
        self._init_error: str | None = None
        self._left_pressed = False
        self._secondary_triggered = False
        self._last_right_click_ts = 0.0
        self._monitors = list_monitors()
        self._platform_hint = self._detect_platform_hint()
        self._init_backend()

    @staticmethod
    def _detect_platform_hint() -> str:
        sys_name = platform.system().lower()
        if sys_name == "darwin":
            return "macOS: otorga permiso de Accesibilidad a tu terminal/Python en Configuración del Sistema."
        if sys_name == "linux":
            session = os.environ.get("XDG_SESSION_TYPE", "").lower()
            if session == "wayland":
                return (
                    "Linux (Wayland): el control de mouse funciona sobre ventanas XWayland; "
                    "para control global de todo el escritorio se recomienda una sesión X11."
                )
            return "Linux (X11): control de mouse nativo listo."
        if sys_name == "windows":
            return "Windows: control de mouse nativo listo (selecciona el monitor del videobeam)."
        return "Control de mouse listo."

    def _init_backend(self) -> None:
        try:
            from pynput.mouse import Button, Controller

            self._controller = Controller()
            self._button_cls = Button
            self._available = True
        except Exception as exc:
            self._available = False
            self._init_error = f"Control de mouse no disponible en este entorno: {exc}"

    def refresh_monitors(self) -> list[MonitorInfo]:
        self._monitors = list_monitors()
        return self._monitors

    def get_status(self) -> dict:
        return {
            "available": self._available,
            "error": self._init_error,
            "hint": self._platform_hint,
            "monitors": [asdict(m) for m in self._monitors],
        }

    def release_all(self) -> None:
        if self._available and self._controller is not None and self._button_cls is not None:
            if self._left_pressed:
                try:
                    self._controller.release(self._button_cls.left)
                except Exception:
                    pass
        self._left_pressed = False
        self._secondary_triggered = False

    def update(
        self,
        u: float,
        v: float,
        detected: bool,
        inside_board: bool,
        active: bool,
        gesture: str,
        target_monitor: int = 0,
    ) -> None:
        if not self._available or self._controller is None or self._button_cls is None:
            return

        if not detected or not inside_board:
            self.release_all()
            return

        mon_idx = min(max(0, target_monitor), len(self._monitors) - 1)
        mon = self._monitors[mon_idx]

        target_x = int(round(mon.x + max(0.0, min(1.0, u)) * max(1, mon.width - 1)))
        target_y = int(round(mon.y + max(0.0, min(1.0, v)) * max(1, mon.height - 1)))

        try:
            self._controller.position = (target_x, target_y)

            should_press = active and gesture == "draw"
            if should_press and not self._left_pressed:
                self._controller.press(self._button_cls.left)
                self._left_pressed = True
            elif not should_press and self._left_pressed:
                self._controller.release(self._button_cls.left)
                self._left_pressed = False

            if gesture == "secondary":
                now = time.monotonic()
                if not self._secondary_triggered and (now - self._last_right_click_ts) > 0.65:
                    self._controller.click(self._button_cls.right, 1)
                    self._secondary_triggered = True
                    self._last_right_click_ts = now
            else:
                self._secondary_triggered = False
        except Exception:
            self._left_pressed = False
