"""Structured diagnostics shared by every backend stage."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# Structured diagnostics
# ---------------------------------------------------------------------------


@dataclass
class Diagnostic:
    """Structured, machine-readable diagnostic shared by every backend stage."""

    code: str
    severity: str
    message: str
    axis: str | None = None
    value: float | None = None
    frame: int | None = None
    count: int = 1

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "count": self.count,
        }
        if self.axis is not None:
            payload["axis"] = self.axis
        if self.value is not None:
            payload["value"] = float(self.value)
        if self.frame is not None:
            payload["frame"] = int(self.frame)
        return payload


class DiagnosticCollector:
    """Deduplicates repeated diagnostics while keeping occurrence counts."""

    def __init__(self) -> None:
        self._items: dict[str, Diagnostic] = {}
        self._order: list[str] = []

    def add(
        self,
        code: str,
        severity: str,
        message: str,
        *,
        axis: str | None = None,
        value: float | None = None,
        frame: int | None = None,
    ) -> Diagnostic:
        key = f"{code}:{axis or ''}"
        existing = self._items.get(key)
        if existing is None:
            diag = Diagnostic(
                code=code,
                severity=severity,
                message=message,
                axis=axis,
                value=value,
                frame=frame,
                count=1,
            )
            self._items[key] = diag
            self._order.append(key)
            return diag
        existing.count += 1
        if existing.frame is None and frame is not None:
            existing.frame = frame
        if existing.value is None and value is not None:
            existing.value = value
        return existing

    def extend(self, diagnostics: Iterable[Diagnostic]) -> None:
        for diag in diagnostics:
            stored = self.add(
                diag.code,
                diag.severity,
                diag.message,
                axis=diag.axis,
                value=diag.value,
                frame=diag.frame,
            )
            stored.count += max(0, diag.count - 1)

    def as_list(self) -> list[Diagnostic]:
        return [self._items[key] for key in self._order]

    def has(self, code: str) -> bool:
        return any(item.code == code for item in self._items.values())

    def has_error(self) -> bool:
        return any(item.severity == "error" for item in self._items.values())
