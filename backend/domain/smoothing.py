"""One Euro Filter for low-latency, jitter-free 2D pointer stabilization (pure domain math)."""

from __future__ import annotations

import math


class _LowPassFilter:
    def __init__(self) -> None:
        self._y: float | None = None

    def reset(self) -> None:
        self._y = None

    def filter(self, value: float, alpha: float) -> float:
        if self._y is None:
            self._y = value
        else:
            self._y = alpha * value + (1.0 - alpha) * self._y
        return self._y

    @property
    def last_value(self) -> float | None:
        return self._y


class OneEuroFilter1D:
    """Adaptive speed-based low-pass filter for a single axis."""

    def __init__(
        self,
        min_cutoff: float = 1.4,
        beta: float = 0.08,
        d_cutoff: float = 1.0,
    ) -> None:
        self.min_cutoff = max(0.01, float(min_cutoff))
        self.beta = max(0.0, float(beta))
        self.d_cutoff = max(0.01, float(d_cutoff))
        self._x_filter = _LowPassFilter()
        self._dx_filter = _LowPassFilter()
        self._last_time: float | None = None

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def reset(self) -> None:
        self._x_filter.reset()
        self._dx_filter.reset()
        self._last_time = None

    def update_params(self, min_cutoff: float, beta: float) -> None:
        self.min_cutoff = max(0.01, float(min_cutoff))
        self.beta = max(0.0, float(beta))

    def filter(self, value: float, timestamp: float) -> float:
        if self._last_time is None:
            self._last_time = timestamp
            self._dx_filter.filter(0.0, 1.0)
            return self._x_filter.filter(value, 1.0)

        dt = timestamp - self._last_time
        self._last_time = timestamp
        if dt <= 1e-6:
            return self._x_filter.last_value if self._x_filter.last_value is not None else value

        prev_x = self._x_filter.last_value if self._x_filter.last_value is not None else value
        dx = (value - prev_x) / dt
        edx = self._dx_filter.filter(dx, self._alpha(self.d_cutoff, dt))
        cutoff = self.min_cutoff + self.beta * abs(edx)
        return self._x_filter.filter(value, self._alpha(cutoff, dt))


class OneEuroFilter2D:
    """2D wrapper around OneEuroFilter1D for normalized board pointer coordinates."""

    def __init__(self, min_cutoff: float = 1.4, beta: float = 0.08) -> None:
        self._fx = OneEuroFilter1D(min_cutoff=min_cutoff, beta=beta)
        self._fy = OneEuroFilter1D(min_cutoff=min_cutoff, beta=beta)

    def reset(self) -> None:
        self._fx.reset()
        self._fy.reset()

    def update_params(self, min_cutoff: float, beta: float) -> None:
        self._fx.update_params(min_cutoff, beta)
        self._fy.update_params(min_cutoff, beta)

    def filter(self, x: float, y: float, timestamp: float) -> tuple[float, float]:
        return (
            self._fx.filter(x, timestamp),
            self._fy.filter(y, timestamp),
        )
