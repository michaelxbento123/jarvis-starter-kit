"""External API clients, one module per integration.

Every client in this package follows the same contract:
- Reads credentials from environment variables (see docs/credentials.md /
  .env.example for the exact names).
- Raises `NotConfigured` if the credentials it needs aren't present, rather
  than silently no-op'ing or crashing on an AttributeError deep in some SDK.
- Never performs a side-effecting/write call directly from a Hermes tool
  handler — write calls live behind shared/actions.py's approval gate.
"""
from __future__ import annotations


class NotConfigured(RuntimeError):
    """Raised when a client is called but its required env vars are missing."""

    def __init__(self, service: str, missing: list[str]):
        self.service = service
        self.missing = missing
        super().__init__(
            f"{service} is not configured — missing env var(s): {', '.join(missing)}. "
            f"See docs/credentials.md."
        )


def require_env(service: str, **names: str | None) -> dict[str, str]:
    """names is {logical_name: value_or_None}. Raises NotConfigured listing
    every missing one at once instead of failing on the first."""
    missing = [k for k, v in names.items() if not v]
    if missing:
        raise NotConfigured(service, missing)
    return {k: v for k, v in names.items()}  # type: ignore[dict-item]
