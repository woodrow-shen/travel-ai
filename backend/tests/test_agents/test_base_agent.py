from typing import Any

import pytest

from app.agents.base import BaseAgent


class ConcreteAgent(BaseAgent):
    @property
    def name(self) -> str:
        return "test"

    @property
    def system_prompt(self) -> str:
        return "You are a test agent."

    @property
    def tools(self) -> list[dict]:
        return [
            {
                "name": "test_tool",
                "description": "A test tool",
                "input_schema": {
                    "type": "object",
                    "properties": {"input": {"type": "string"}},
                    "required": ["input"],
                },
            }
        ]

    async def execute_tool(self, tool_name: str, tool_input: dict) -> Any:
        if tool_name == "test_tool":
            return {"result": f"processed: {tool_input['input']}"}
        return {"error": "unknown tool"}


def test_base_agent_is_abstract():
    with pytest.raises(TypeError):
        BaseAgent()


def test_concrete_agent_instantiation():
    agent = ConcreteAgent()
    assert agent.name == "test"
    assert agent.system_prompt == "You are a test agent."
    assert len(agent.tools) == 1
    assert agent.tools[0]["name"] == "test_tool"


async def test_execute_tool():
    agent = ConcreteAgent()
    result = await agent.execute_tool("test_tool", {"input": "hello"})
    assert result == {"result": "processed: hello"}


async def test_execute_unknown_tool():
    agent = ConcreteAgent()
    result = await agent.execute_tool("unknown", {})
    assert result == {"error": "unknown tool"}


class QuotaAgent(ConcreteAgent):
    async def execute_tool(self, tool_name: str, tool_input: dict) -> Any:
        from app.clients.rapidapi_base import QuotaExceededError

        raise QuotaExceededError(["kiwi"])


async def test_run_tool_turns_quota_exhaustion_into_tool_error():
    """Claude gets a clear error to relay instead of an empty result list."""
    result = await QuotaAgent(locale="en").run_tool("test_tool", {"input": "x"})
    assert result["code"] == "quota_exceeded"
    assert "request limit" in result["error"]


async def test_run_tool_passes_normal_results_through():
    assert await ConcreteAgent().run_tool("test_tool", {"input": "x"}) == {
        "result": "processed: x"
    }


# --- Streaming tool loop (used by the chat coordinator) ---


class _FakeStream:
    def __init__(self, texts, content, stop_reason):
        self._texts, self._final = texts, type(
            "Msg", (), {"content": content, "stop_reason": stop_reason}
        )()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    @property
    def text_stream(self):
        async def gen():
            for t in self._texts:
                yield t

        return gen()

    async def get_final_message(self):
        return self._final


class _Block:
    def __init__(self, **kw):
        self.__dict__.update(kw)


async def test_run_stream_yields_text_and_tool_events_then_continues():
    agent = ConcreteAgent()
    tool_block = _Block(type="tool_use", id="tu1", name="test_tool", input={"input": "x"})
    streams = iter([
        _FakeStream(["Let me ", "check."], [_Block(type="text", text="Let me check."), tool_block],
                    "tool_use"),
        _FakeStream(["Done: ", "x"], [_Block(type="text", text="Done: x")], "end_turn"),
    ])
    calls = []

    def fake_stream(**kwargs):
        calls.append(kwargs["messages"][:])
        return next(streams)

    agent.client = type("C", (), {})()
    agent.client.messages = type("M", (), {"stream": staticmethod(fake_stream)})()

    events = [e async for e in agent.run_stream([{"role": "user", "content": "hi"}])]

    assert events == [
        ("text", "Let me "),
        ("text", "check."),
        ("tool", {"name": "test_tool", "input": {"input": "x"}}),
        ("text", "Done: "),
        ("text", "x"),
    ]
    # Second turn sent the tool result back to Claude
    second = calls[1]
    assert second[-1]["role"] == "user"
    assert second[-1]["content"][0]["type"] == "tool_result"
    assert second[-1]["content"][0]["tool_use_id"] == "tu1"
    assert "processed: x" in second[-1]["content"][0]["content"]
