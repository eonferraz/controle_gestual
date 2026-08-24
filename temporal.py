from __future__ import annotations

import math
from dataclasses import dataclass


def _smoothing_factor(dt: float, cutoff: float) -> float:
    cutoff = max(1e-5, cutoff)
    r = 2.0 * math.pi * cutoff * max(1e-6, dt)
    return r / (r + 1.0)


class LowPass:
    def __init__(self) -> None:
        self.initialized = False
        self.value = 0.0

    def filter(self, value: float, alpha: float) -> float:
        if not self.initialized:
            self.value = value
            self.initialized = True
            return value
        self.value = alpha * value + (1.0 - alpha) * self.value
        return self.value

    def reset(self) -> None:
        self.initialized = False
        self.value = 0.0


class OneEuroFilter:
    def __init__(self, min_cutoff: float = 0.85, beta: float = 0.70, d_cutoff: float = 1.0) -> None:
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)
        self._x = LowPass()
        self._dx = LowPass()
        self._last_raw: float | None = None
        self._last_t: float | None = None

    def configure(self, min_cutoff: float, beta: float, d_cutoff: float) -> None:
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)

    def filter(self, value: float, timestamp: float) -> float:
        if self._last_t is None or self._last_raw is None:
            self._last_t = timestamp
            self._last_raw = value
            return self._x.filter(value, 1.0)

        dt = max(1e-4, timestamp - self._last_t)
        derivative = (value - self._last_raw) / dt
        d_alpha = _smoothing_factor(dt, self.d_cutoff)
        derivative_hat = self._dx.filter(derivative, d_alpha)
        cutoff = self.min_cutoff + self.beta * abs(derivative_hat)
        alpha = _smoothing_factor(dt, cutoff)
        result = self._x.filter(value, alpha)
        self._last_t = timestamp
        self._last_raw = value
        return result

    def reset(self) -> None:
        self._x.reset()
        self._dx.reset()
        self._last_raw = None
        self._last_t = None


@dataclass
class StableGesture:
    current: str = "NEUTRAL"
    current_since: float = 0.0
    candidate: str = "NEUTRAL"
    candidate_since: float = 0.0
    last_observed_at: float = 0.0


class GestureStabilizer:
    """Máquina de estados temporal leve para gestos.

    Estados expostos para diagnóstico:
    IDLE -> CANDIDATE -> CONFIRMED -> HOLDING -> RELEASING.
    """

    def __init__(self, confirmation_seconds: float = 0.10, release_seconds: float = 0.10, hold_seconds: float = 0.35) -> None:
        self.confirmation_seconds = max(0.0, float(confirmation_seconds))
        self.release_seconds = max(0.0, float(release_seconds))
        self.hold_seconds = max(0.05, float(hold_seconds))
        self.state = StableGesture()

    def configure(self, confirmation_seconds: float, release_seconds: float, hold_seconds: float | None = None) -> None:
        self.confirmation_seconds = max(0.0, float(confirmation_seconds))
        self.release_seconds = max(0.0, float(release_seconds))
        if hold_seconds is not None:
            self.hold_seconds = max(0.05, float(hold_seconds))

    def update(self, observed: str, now: float) -> tuple[str, bool, bool]:
        state = self.state
        state.last_observed_at = now
        if observed != state.candidate:
            state.candidate = observed
            state.candidate_since = now

        previous = state.current
        required = self.release_seconds if observed == "NEUTRAL" else self.confirmation_seconds
        if observed != state.current and now - state.candidate_since >= required:
            state.current = observed
            state.current_since = now

        entered = state.current != previous and state.current != "NEUTRAL"
        exited = state.current != previous and previous != "NEUTRAL"
        return state.current, entered, exited

    def missing(self, now: float, grace_seconds: float) -> tuple[str, bool, bool]:
        state = self.state
        previous = state.current
        if state.last_observed_at and now - state.last_observed_at < max(0.0, grace_seconds):
            return state.current, False, False
        if state.candidate != "NEUTRAL":
            state.candidate = "NEUTRAL"
            state.candidate_since = now
        if state.current != "NEUTRAL" and now - state.candidate_since >= self.release_seconds:
            state.current = "NEUTRAL"
            state.current_since = now
        return state.current, False, previous != "NEUTRAL" and state.current == "NEUTRAL"

    def diagnostic(self, now: float) -> dict[str, float | str]:
        s = self.state
        if s.current == "NEUTRAL":
            if s.candidate != "NEUTRAL":
                phase = "CANDIDATE"
                required = max(1e-6, self.confirmation_seconds)
                progress = min(1.0, max(0.0, (now - s.candidate_since) / required))
            else:
                phase = "IDLE"
                progress = 0.0
        elif s.candidate != s.current:
            phase = "RELEASING"
            required = self.release_seconds if s.candidate == "NEUTRAL" else self.confirmation_seconds
            progress = min(1.0, max(0.0, (now - s.candidate_since) / max(1e-6, required)))
        else:
            held_for = max(0.0, now - s.current_since)
            phase = "HOLDING" if held_for >= self.hold_seconds else "CONFIRMED"
            progress = min(1.0, held_for / max(1e-6, self.hold_seconds))
        return {
            "phase": phase,
            "current": s.current,
            "candidate": s.candidate,
            "progress": progress,
        }

    def reset(self) -> None:
        self.state = StableGesture()
