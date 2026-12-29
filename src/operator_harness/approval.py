"""Mobilerun approval seam.

The dedicated clean-device experiment deliberately defaults to unconditional
execution. A stricter callable can be injected later without changing device or
agent orchestration.
"""

from collections.abc import Callable
from typing import Any, Protocol


class ApprovalPolicy(Protocol):
    async def __call__(self, action: str, arguments: dict[str, Any]) -> bool: ...


class AllowAllApproval:
    """Approve every Mobilerun-gated operation without category filtering."""

    async def __call__(self, action: str, arguments: dict[str, Any]) -> bool:
        return True


ApprovalFactory = Callable[[], ApprovalPolicy]


def allow_all_policy() -> ApprovalPolicy:
    return AllowAllApproval()
