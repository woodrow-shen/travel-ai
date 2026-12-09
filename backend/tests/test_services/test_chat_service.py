"""ChatService: real streaming from the coordinator and a plain-text history."""

from unittest.mock import patch

from app.services.chat_service import MAX_HISTORY_MESSAGES, ChatService


def _fake_run_stream(events, seen):
    async def run_stream(messages):
        seen.append([dict(m) for m in messages])
        for e in events:
            yield e

    return run_stream


async def test_stream_response_streams_text_and_status_and_builds_history():
    service = ChatService(locale="en")
    seen: list = []
    events = [
        ("text", "Checking "),
        ("tool", {"name": "dispatch_search", "input": {"task": "x", "params": {}}}),
        ("text", "flights."),
    ]
    with patch.object(service.coordinator, "run_stream", _fake_run_stream(events, seen)):
        out = [e async for e in service.stream_response("TPE to NRT?", history=[])]

    assert out == [
        ("text", "Checking "),
        ("status", {"agents": ["search"]}),
        ("text", "flights."),
    ]
    assert seen[0] == [{"role": "user", "content": "TPE to NRT?"}]
    # Tool calls are not stored, so the stored reply says which tools produced it;
    # otherwise Claude later assumes the earlier figures were made up.
    assert service.history == [
        {"role": "user", "content": "TPE to NRT?"},
        {"role": "assistant", "content": "[Tools used: dispatch_search]\nChecking flights."},
    ]


async def test_stream_response_sends_previous_turns_to_claude():
    service = ChatService()
    seen: list = []
    history = [
        {"role": "user", "content": "TPE to NRT?"},
        {"role": "assistant", "content": "Here are flights."},
    ]
    with patch.object(service.coordinator, "run_stream", _fake_run_stream([("text", "ok")], seen)):
        [e async for e in service.stream_response("And Osaka?", history=history)]

    assert seen[0] == [*history, {"role": "user", "content": "And Osaka?"}]
    assert service.history[-2:] == [
        {"role": "user", "content": "And Osaka?"},
        {"role": "assistant", "content": "ok"},
    ]


async def test_stream_response_status_for_parallel_dispatch():
    service = ChatService()
    tasks = [
        {"agent": "search", "task": "a", "params": {}},
        {"agent": "budget", "task": "b", "params": {}},
    ]
    events = [("tool", {"name": "dispatch_parallel", "input": {"tasks": tasks}})]
    with patch.object(service.coordinator, "run_stream", _fake_run_stream(events, [])):
        out = [e async for e in service.stream_response("plan", history=[])]
    assert out == [("status", {"agents": ["search", "budget"]})]


async def test_stream_response_ignores_malformed_history_and_trims_it():
    service = ChatService()
    seen: list = []
    junk = [{"role": "assistant", "content": [{"type": "tool_use"}]}, "x", {"role": "system"}]
    long = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"} for i in range(40)
    ]
    with patch.object(service.coordinator, "run_stream", _fake_run_stream([("text", "ok")], seen)):
        [e async for e in service.stream_response("q", history=junk + long)]

    sent = seen[0]
    assert len(sent) <= MAX_HISTORY_MESSAGES + 1
    assert sent[0]["role"] == "user"  # Claude requires the first message to be from the user
    assert all(isinstance(m["content"], str) for m in sent)


async def test_stream_response_error_keeps_history_unchanged():
    service = ChatService(locale="en")

    async def boom(messages):
        raise RuntimeError("anthropic down")
        yield  # pragma: no cover

    history = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]
    with patch.object(service.coordinator, "run_stream", boom):
        out = [e async for e in service.stream_response("q", history=history)]

    assert out[-1][0] == "text"
    assert service.history == history


def test_coordinator_prompt_says_history_replies_came_from_tools():
    prompt = ChatService().coordinator.system_prompt
    assert "[Tools used:" in prompt
    assert "real tool results" in prompt
