"""Verification states and the rule that unverified inputs can never PASS."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class Status(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"


# Only these evidence levels allow a geometric PASS to remain a PASS.
VERIFIED_EVIDENCE = frozenset({"datasheet", "measured", "prototype_verified"})


@dataclass
class Check:
    id: str
    title: str
    geometric: Status                  # result measured on the generated CAD
    status: Status                     # geometric, downgraded by input evidence
    message: str = ""
    measured: object = None
    required: object = None
    unverified_inputs: list[str] = field(default_factory=list)
    critical: bool = True              # FAIL/UNKNOWN blocks manufacturing approval

    def to_dict(self) -> dict:
        data = asdict(self)
        data["geometric"] = self.geometric.value
        data["status"] = self.status.value
        return data


class Report:
    def __init__(self) -> None:
        self.checks: list[Check] = []

    def add(self, check_id: str, title: str, result: Status | bool, message: str = "", *,
            measured=None, required=None, inputs=(), critical: bool = True) -> Check:
        """``inputs`` are (name, confidence) pairs the result depends on."""
        if isinstance(result, bool):
            result = Status.PASS if result else Status.FAIL
        weak = sorted({f"{name} ({confidence})" for name, confidence in inputs
                       if confidence not in VERIFIED_EVIDENCE})
        effective = Status.UNKNOWN if result is Status.PASS and weak else result
        check = Check(check_id, title, result, effective, message, measured, required, weak, critical)
        self.checks.append(check)
        return check

    def count(self, status: Status) -> int:
        return sum(1 for c in self.checks if c.status is status)

    @property
    def geometric_failures(self) -> list[Check]:
        return [c for c in self.checks if c.geometric is Status.FAIL]

    @property
    def approved_for_manufacturing(self) -> bool:
        return bool(self.checks) and not any(
            c.critical and c.status in (Status.FAIL, Status.UNKNOWN) for c in self.checks)

    def to_dict(self) -> dict:
        return {
            "approved_for_manufacturing": self.approved_for_manufacturing,
            "summary": {s.value: self.count(s) for s in Status},
            "geometric_fail_count": len(self.geometric_failures),
            "checks": [c.to_dict() for c in self.checks],
        }
