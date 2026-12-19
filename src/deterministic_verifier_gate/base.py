"""Plugin interfaces and VerificationGate composer."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class NormalizationResult:
    """Output of a Normalizer pass."""

    normalized_prompt: str
    context: dict[str, Any] = field(default_factory=dict)
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class VerificationResult:
    """Output of a Verifier pass."""

    status: str
    payload: dict[str, Any] | None
    error_reason: str | None = None


class Normalizer(ABC):
    """Base class for deterministic pre-extraction normalizers."""

    @abstractmethod
    def normalize(self, prompt: str) -> NormalizationResult:
        """Normalize raw prompt text and extract unambiguous authoritative context."""


class Verifier(ABC):
    """Base class for deterministic post-extraction verifiers."""

    @abstractmethod
    def verify(
        self,
        extracted: dict[str, Any] | None,
        *,
        context: dict[str, Any] | None = None,
    ) -> VerificationResult:
        """Validate extracted JSON and recompute deterministic fields."""


class VerificationGate:
    """Composes a Normalizer and Verifier with authoritative single-value context pass."""

    def __init__(self, normalizer: Normalizer, verifier: Verifier) -> None:
        self.normalizer = normalizer
        self.verifier = verifier

    def run(self, prompt: str, extracted: dict[str, Any] | None) -> VerificationResult:
        norm = self.normalizer.normalize(prompt)
        status = str((extracted or {}).get("status", "OK")).strip().upper() if isinstance(extracted, dict) else ""
        # Authoritative context is only overlaid when the model did not refuse.
        ctx = norm.context if status == "OK" else None
        return self.verifier.verify(extracted, context=ctx)
