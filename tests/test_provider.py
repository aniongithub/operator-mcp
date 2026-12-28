import json

import httpx
import pytest
from mobilerun.models.screen import ScreenView
from mobilerun_agents.agent.action_selector.decision_model.base import (
    ActionCandidate,
    DecisionInput,
)
from mobilerun_core import Action

from operator_harness import (
    OpenAICompatibleDecisionModel,
    ProviderCapabilityError,
    ProviderConfig,
)


async def configured_model(handler, *, model_name="vision-model"):
    model = OpenAICompatibleDecisionModel(
        ProviderConfig(
            base_url="https://provider.example/v1",
            model=model_name,
            api_key="private-key",
            headers={"X-Custom": "private-header"},
        )
    )
    await model._client.aclose()
    model._client = httpx.AsyncClient(
        base_url="https://provider.example/v1",
        transport=httpx.MockTransport(handler),
        headers={"Authorization": "Bearer private-key", "X-Custom": "private-header"},
    )
    return model


def decision_input() -> DecisionInput:
    return DecisionInput(
        goal="open settings",
        state=ScreenView(formatted_text="packageName=com.android.launcher"),
        screenshot=b"png-bytes",
        options=(
            ActionCandidate(
                Action("start_app", {"app_id": "com.android.settings"}, "device"),
                "start_app Settings",
            ),
        ),
        instructions="Choose one action.",
    )


@pytest.mark.asyncio
async def test_discovers_model_and_parses_streamed_native_tool_call() -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "vision-model"}]})
        payload = json.loads(request.content)
        assert payload["stream"] is True
        assert payload["tools"][0]["function"]["name"] == "choose_action"
        assert payload["tool_choice"] == "required"
        image = payload["messages"][1]["content"][1]["image_url"]["url"]
        assert image.startswith("data:image/png;base64,")
        chunks = [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "function": {
                                        "name": "choose_action",
                                        "arguments": '{"abstain":false,',
                                    },
                                }
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "function": {
                                        "arguments": '"option_index":0,"thought":"open"}',
                                    },
                                }
                            ]
                        }
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 4},
            },
        ]
        body = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks)
        body += "data: [DONE]\n\n"
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})

    model = await configured_model(handler)
    try:
        assert await model.validate() == "vision-model"
        decision = await model.decide(decision_input())
    finally:
        await model.aclose()

    assert decision is not None
    assert decision.option_index == 0
    assert decision.thought == "open"
    assert model.last_metrics is not None
    assert model.last_metrics.streamed is True
    assert requests[-1].headers["authorization"] == "Bearer private-key"


@pytest.mark.asyncio
async def test_falls_back_to_nonstreaming_tool_calls() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "vision-model"}]})
        payload = json.loads(request.content)
        if payload.get("stream") is True:
            return httpx.Response(422)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "function": {
                                        "name": "choose_action",
                                        "arguments": json.dumps(
                                            {
                                                "abstain": False,
                                                "option_index": 0,
                                                "thought": "open",
                                            }
                                        ),
                                    }
                                }
                            ]
                        }
                    }
                ]
            },
        )

    model = await configured_model(handler)
    try:
        await model.validate()
        decision = await model.decide(decision_input())
    finally:
        await model.aclose()

    assert decision is not None and decision.option_index == 0
    assert model.last_metrics is not None and model.last_metrics.streamed is False


@pytest.mark.asyncio
async def test_requires_configured_model_when_multiple_are_available() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"id": "one"}, {"id": "two"}]})

    model = OpenAICompatibleDecisionModel(
        ProviderConfig(base_url="https://provider.example/v1")
    )
    await model._client.aclose()
    model._client = httpx.AsyncClient(
        base_url="https://provider.example/v1",
        transport=httpx.MockTransport(handler),
    )
    try:
        with pytest.raises(ProviderCapabilityError, match="OPERATOR_OPENAI_MODEL"):
            await model.validate()
    finally:
        await model.aclose()


@pytest.mark.asyncio
async def test_missing_native_tool_call_is_a_capability_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "vision-model"}]})
        payload = json.loads(request.content)
        if payload.get("stream") is True:
            return httpx.Response(422)
        return httpx.Response(200, json={"choices": [{"message": {"content": "click"}}]})

    model = await configured_model(handler)
    try:
        await model.validate()
        with pytest.raises(ProviderCapabilityError, match="required choose_action"):
            await model.decide(decision_input())
    finally:
        await model.aclose()
