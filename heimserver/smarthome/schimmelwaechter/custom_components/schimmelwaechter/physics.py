"""Feuchte-Formeln (Magnus, über Wasser)."""

from __future__ import annotations

import math

A, B = 17.62, 243.12


def saturation_hpa(temp: float) -> float:
    return 6.112 * math.exp(A * temp / (B + temp))


def vapour_hpa(temp: float, rh: float) -> float:
    return saturation_hpa(temp) * rh / 100.0


def dew_point(temp: float, rh: float) -> float:
    g = math.log(max(rh, 0.1) / 100.0) + A * temp / (B + temp)
    return B * g / (A - g)


def absolute_g_m3(temp: float, rh: float) -> float:
    return 216.7 * vapour_hpa(temp, rh) / (273.15 + temp)


def rh_at(temp_from: float, rh: float, temp_to: float) -> float:
    """Relative Feuchte derselben Luft bei einer anderen Temperatur (max. 100 %)."""
    return min(100.0, vapour_hpa(temp_from, rh) / saturation_hpa(temp_to) * 100.0)


def surface_temp(inside: float, outside: float, frsi: float) -> float:
    return outside + frsi * (inside - outside)
