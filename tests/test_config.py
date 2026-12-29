import pytest

from operator_harness import ConfigurationError, HarnessConfig, ProviderConfig


def test_provider_accepts_arbitrary_openai_compatible_url() -> None:
    config = ProviderConfig(
        base_url="https://models.example.com/custom",
        model="vision-model",
        api_key="private",
        headers={"X-Custom-Auth": "secret"},
    )

    assert config.base_url == "https://models.example.com/custom/v1"
    assert config.model == "vision-model"
    assert "private" not in repr(config)
    assert "secret" not in repr(config)


def test_provider_timeout_multiplier_applies_to_requests() -> None:
    config = ProviderConfig(
        base_url="http://localhost:1234/v1",
        timeout_seconds=120,
        timeout_multiplier=2,
    )

    assert config.effective_timeout_seconds == 240


def test_provider_preserves_existing_v1_path() -> None:
    assert ProviderConfig(base_url="http://127.0.0.1:1234/v1").base_url == (
        "http://127.0.0.1:1234/v1"
    )


def test_environment_requires_provider_url(monkeypatch) -> None:
    monkeypatch.delenv("OPERATOR_OPENAI_BASE_URL", raising=False)

    with pytest.raises(ConfigurationError, match="OPERATOR_OPENAI_BASE_URL"):
        HarnessConfig.from_environment()


def test_full_trace_is_experimental_default() -> None:
    config = HarnessConfig(
        provider=ProviderConfig(base_url="https://provider.example/v1")
    )

    assert config.trace_mode == "full"


def test_invalid_trace_mode_is_rejected() -> None:
    with pytest.raises(ConfigurationError, match="TRACE_MODE"):
        HarnessConfig(
            provider=ProviderConfig(base_url="https://provider.example/v1"),
            trace_mode="private",
        )


def test_non_allow_all_builtin_policy_is_rejected() -> None:
    with pytest.raises(ConfigurationError, match="allow_all"):
        HarnessConfig(
            provider=ProviderConfig(base_url="https://provider.example/v1"),
            approval_policy="production",
        )


def test_environment_parses_optional_headers(monkeypatch) -> None:
    monkeypatch.setenv("OPERATOR_OPENAI_BASE_URL", "http://localhost:1234")
    monkeypatch.setenv("OPERATOR_OPENAI_HEADERS", '{"X-Test":"value"}')

    config = HarnessConfig.from_environment()

    assert config.provider.headers == {"X-Test": "value"}
