"""Portal-backed mobile operator harness."""

# ruff: noqa: E402

import os

os.environ["DO_NOT_TRACK"] = "1"

from operator_harness.approval import AllowAllApproval, ApprovalPolicy, allow_all_policy
from operator_harness.config import (
    ConfigurationError,
    DeviceConfig,
    HarnessConfig,
    ProviderConfig,
)
from operator_harness.device import (
    AdbStateOracle,
    AndroidState,
    DeviceConnectionError,
    PortalDeviceSession,
    discover_usb_serial,
)
from operator_harness.geometry import CoordinateAdapter, NormalizedPoint
from operator_harness.provider import (
    OpenAICompatibleDecisionModel,
    ProviderCapabilityError,
    ProviderError,
    ProviderMetrics,
    VisibleVerification,
)
from operator_harness.runner import HarnessRunner, RunResult

__all__ = [
    "AdbStateOracle",
    "AllowAllApproval",
    "ApprovalPolicy",
    "AndroidState",
    "ConfigurationError",
    "CoordinateAdapter",
    "DeviceConfig",
    "DeviceConnectionError",
    "HarnessConfig",
    "HarnessRunner",
    "NormalizedPoint",
    "OpenAICompatibleDecisionModel",
    "PortalDeviceSession",
    "ProviderCapabilityError",
    "ProviderConfig",
    "ProviderError",
    "ProviderMetrics",
    "RunResult",
    "VisibleVerification",
    "allow_all_policy",
    "discover_usb_serial",
]
