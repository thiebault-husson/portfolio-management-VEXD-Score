"""Exposure management rules based on VEXD score."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ExposureRecommendation:
    status: str
    suggested_reduction_pct: int
    target_exposure_pct: int
    action: str


EXPOSURE_RULES = [
    (85, 100, "Strong Hold", 0, 100, "Hold"),
    (75, 84, "Hold", 0, 100, "Hold"),
    (65, 74, "Light Trim", 10, 90, "Trim"),
    (55, 64, "Moderate Trim", 20, 80, "Trim"),
    (45, 54, "Significant Trim", 35, 65, "Trim"),
    (35, 44, "Aggressive Reduction", 50, 50, "Aggressive Reduction"),
    (25, 34, "Defensive Position", 75, 25, "Defensive Position"),
    (0, 24, "Exit Candidate", 100, 0, "Exit"),
]


def get_exposure_recommendation(vexd_score: int) -> ExposureRecommendation:
    """Map VEXD score to exposure recommendation."""
    for low, high, status, reduction, target, action in EXPOSURE_RULES:
        if low <= vexd_score <= high:
            return ExposureRecommendation(
                status=status,
                suggested_reduction_pct=reduction,
                target_exposure_pct=target,
                action=action,
            )
    return ExposureRecommendation(
        status="Exit Candidate",
        suggested_reduction_pct=100,
        target_exposure_pct=0,
        action="Exit",
    )
