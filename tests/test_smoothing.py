"""Tests for One Euro 2D smoothing filter (pure domain layer)."""

from backend.domain.smoothing import OneEuroFilter2D


def test_smoothing_reduces_jitter_on_noisy_stationary_signal():
    flt = OneEuroFilter2D(min_cutoff=1.0, beta=0.05)
    t = 0.0
    outputs = []
    for i in range(40):
        noise = 0.015 if i % 2 == 0 else -0.015
        ox, oy = flt.filter(0.5 + noise, 0.5 - noise, t)
        outputs.append((ox, oy))
        t += 1.0 / 30.0

    tail_x = [p[0] for p in outputs[15:]]
    assert (max(tail_x) - min(tail_x)) < 0.012


def test_smoothing_tracks_fast_motion_with_low_lag():
    flt = OneEuroFilter2D(min_cutoff=1.4, beta=0.2)
    t = 0.0
    x = 0.0
    for _ in range(30):
        x += 0.03
        ox, _ = flt.filter(x, 0.5, t)
        t += 1.0 / 30.0
    assert abs(ox - x) < 0.08
