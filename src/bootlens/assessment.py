"""One number for a whole image, plus a sentence that explains it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from .model import Finding, Timeline
from .policy import Policy


@dataclass
class Assessment:
    score: int
    grade: str
    errors: int
    warnings: int
    infos: int
    halted: bool
    total_seconds: float
    budget_seconds: Optional[float]
    headline: str

    @classmethod
    def compute(cls, findings: List[Finding], timeline: Timeline,
                policy: Policy) -> "Assessment":
        errors = sum(1 for item in findings if item.severity == "error")
        warnings = sum(1 for item in findings if item.severity == "warning")
        infos = sum(1 for item in findings if item.severity == "info")

        penalty = min(errors * 12, 60) + min(warnings * 4, 20) + min(infos, 5)
        if timeline.halted:
            penalty += 25
        over = False
        if policy.budget_seconds is not None and not timeline.halted:
            if timeline.total > policy.budget_seconds:
                over = True
                penalty += 8
        score = max(0, min(100, 100 - penalty))

        if score >= 90:
            grade = "A"
        elif score >= 75:
            grade = "B"
        elif score >= 60:
            grade = "C"
        elif score >= 40:
            grade = "D"
        else:
            grade = "F"

        if timeline.halted and timeline.halted_at:
            headline = "The startup script stops at %r and never reaches the rest of the image" % (
                timeline.halted_at.get("command", "a foreground resource manager").strip(),)
        elif errors:
            headline = "%d blocking problem(s) with the boot sequence" % errors
        elif warnings:
            headline = "%d warning(s); the sequence works but is fragile" % warnings
        elif over:
            headline = "The sequence is consistent but slower than the configured budget"
        else:
            headline = "Boot order, priorities and image composition are consistent"

        return cls(score=score, grade=grade, errors=errors, warnings=warnings,
                   infos=infos, halted=timeline.halted,
                   total_seconds=timeline.total,
                   budget_seconds=policy.budget_seconds, headline=headline)

    def as_dict(self) -> dict:
        return {
            "score": self.score,
            "grade": self.grade,
            "errors": self.errors,
            "warnings": self.warnings,
            "infos": self.infos,
            "halted": self.halted,
            "modelled_seconds": round(self.total_seconds, 3),
            "budget_seconds": self.budget_seconds,
            "headline": self.headline,
        }
