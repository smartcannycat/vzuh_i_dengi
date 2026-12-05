"""Domain exceptions with stable machine-readable error codes."""

from __future__ import annotations

from typing import Any


class FreshAutoorderError(Exception):
    """Base exception for the fresh-autoorder microservice."""

    code: str = "FRESH_AUTOORDER_ERROR"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code
        self.message = message
        self.details = details or {}


class LeakageAttemptError(FreshAutoorderError):
    """Raised when forbidden future, actual weather, or latent columns are detected."""

    code = "LEAKAGE_ATTEMPT"


class DataQualityBlockedError(FreshAutoorderError):
    """Raised when blocking Data Quality Gates prevent processing."""

    code = "DQ_BLOCKED"


class EconomicsValidationError(FreshAutoorderError):
    """Raised when SKU economic invariants (p > c > 0, Cu > 0, Co > 0) fail."""

    code = "DQ_ECONOMICS_INVALID"


class InvalidConfigurationError(FreshAutoorderError):
    """Raised when branch, supplier, or training YAML configuration is invalid."""

    code = "INVALID_CONFIGURATION"


class IdempotencyConflictError(FreshAutoorderError):
    """Raised when an Idempotency-Key is reused with a different request payload."""

    code = "IDEMPOTENCY_CONFLICT"


class ResourceNotFoundError(FreshAutoorderError):
    """Raised when a requested forecast run or model version does not exist."""

    code = "NOT_FOUND"
