from operator_harness import (
    AgentLoop,
    Device,
    DeviceAction,
    Frame,
    FrameSource,
    Geometry,
    ModelClient,
    ModelRequest,
    ModelResponse,
    Point,
    RunResult,
    Size,
    VerificationResult,
    Verifier,
)


FRAME = Frame(data=b"frame", size=Size(width=10, height=20))


class StubFrameSource:
    def next_frame(self) -> Frame:
        return FRAME


class StubModelClient:
    def complete(self, request: ModelRequest) -> ModelResponse:
        return ModelResponse(text=request.instruction)


class StubDevice:
    def perform(self, action: DeviceAction) -> None:
        self.last_action = action


class StubGeometry:
    def map_point(self, point: Point, source: Size, target: Size) -> Point:
        return point


class StubVerifier:
    def verify(self, task: str, before: Frame, after: Frame) -> VerificationResult:
        return VerificationResult(passed=before == after, reason=task)


class StubAgentLoop:
    def run(self, task: str) -> RunResult:
        return RunResult(completed=bool(task), steps=1)


def test_structural_contracts_accept_minimal_implementations() -> None:
    assert isinstance(StubFrameSource(), FrameSource)
    assert isinstance(StubModelClient(), ModelClient)
    assert isinstance(StubDevice(), Device)
    assert isinstance(StubGeometry(), Geometry)
    assert isinstance(StubVerifier(), Verifier)
    assert isinstance(StubAgentLoop(), AgentLoop)


def test_contract_values_flow_without_an_implementation_runtime() -> None:
    request = ModelRequest(instruction="inspect", frame=StubFrameSource().next_frame())
    response = StubModelClient().complete(request)
    result = StubVerifier().verify(request.instruction, request.frame, request.frame)

    assert response == ModelResponse(text="inspect")
    assert result == VerificationResult(passed=True, reason="inspect")
