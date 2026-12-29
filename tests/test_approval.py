import pytest
from mobilerun_core.hitl import _approve

from operator_harness import AllowAllApproval, DeviceConfig, HarnessConfig, HarnessRunner
from operator_harness.config import ProviderConfig


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "action",
    [
        "device.tap_element",
        "device.install_app",
        "device.uninstall_app",
        "device.delete_file",
        "device.recover_portal",
        "device.disable_portal_keyboard",
        "device.create_cloud",
        "device.terminate_cloud",
    ],
)
async def test_allow_all_policy_approves_every_mobilerun_gate(action) -> None:
    gate = AllowAllApproval()

    await _approve(gate, action, {"sensitive": "not logged"})


@pytest.mark.asyncio
async def test_runner_propagates_injected_policy_to_portal_session() -> None:
    class InjectedPolicy:
        async def __call__(self, action, arguments):
            return True

    policy = InjectedPolicy()
    runner = HarnessRunner(
        HarnessConfig(
            provider=ProviderConfig(
                base_url="https://provider.example/v1",
                model="model",
            ),
            device=DeviceConfig(serial="test-device"),
        ),
        approval_policy=policy,
    )
    await runner.provider.aclose()

    assert runner.approval_policy is policy
    assert runner._session._hitl_gate is policy


def test_experimental_default_is_explicitly_allow_all() -> None:
    config = HarnessConfig(
        provider=ProviderConfig(
            base_url="https://provider.example/v1",
            model="model",
        )
    )

    assert config.approval_policy == "allow_all"
