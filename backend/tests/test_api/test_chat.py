"""POST /api/v1/chat: SSE format and persisted conversation history (Claude is mocked)."""

import json
from unittest.mock import patch

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models.chat_session import ChatSession
from tests.conftest import TEST_DATABASE_URL


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def _fake_run_stream(reply: str, seen: list):
    async def run_stream(self, messages):
        seen.append([dict(m) for m in messages])
        yield ("tool", {"name": "dispatch_search", "input": {}})
        for word in reply.split(" "):
            yield ("text", word + " ")

    return run_stream


async def test_chat_streams_and_remembers_the_conversation(
    client: AsyncClient, auth_headers, db_session: AsyncSession
):
    engine = create_async_engine(TEST_DATABASE_URL)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    seen: list = []
    try:
        with (
            patch("app.api.v1.chat.async_session_factory", factory),
            patch(
                "app.agents.coordinator.CoordinatorAgent.run_stream",
                _fake_run_stream("Flights found", seen),
            ),
        ):
            first = await client.post(
                "/api/v1/chat", json={"message": "TPE to NRT?"}, headers=auth_headers
            )
            events = _parse_sse(first.text)
            session_id = events[-1][1]["session_id"]

            second = await client.post(
                "/api/v1/chat",
                json={"message": "And Osaka?", "session_id": session_id},
                headers=auth_headers,
            )
    finally:
        await engine.dispose()

    # Without no-transform, `next start` gzips the proxied stream and holds it back until the end
    assert "no-transform" in first.headers["cache-control"]
    assert [e for e, _ in events] == ["status", "text", "text", "done"]
    assert events[0][1] == {"agents": ["search"]}
    assert events[1][1] == {"content": "Flights "}
    assert second.status_code == 200

    # The second request sent the first exchange to Claude
    assert seen[1][:2] == [
        {"role": "user", "content": "TPE to NRT?"},
        {"role": "assistant", "content": "[Tools used: dispatch_search]\nFlights found"},
    ]

    row = (
        await db_session.execute(select(ChatSession).where(ChatSession.id == session_id))
    ).scalar_one()
    await db_session.refresh(row)
    assert [m["content"] for m in row.messages] == [
        "TPE to NRT?",
        "[Tools used: dispatch_search]\nFlights found",
        "And Osaka?",
        "[Tools used: dispatch_search]\nFlights found",
    ]


async def test_get_session_returns_messages_without_tool_marker(
    client: AsyncClient, auth_headers, db_session: AsyncSession, test_user
):
    session = ChatSession(
        user_id=test_user.id,
        title="TPE to NRT?",
        messages=[
            {"role": "user", "content": "TPE to NRT?"},
            {"role": "assistant", "content": "[Tools used: dispatch_search]\nFlights found"},
        ],
    )
    db_session.add(session)
    await db_session.commit()

    resp = await client.get(f"/api/v1/chat/{session.id}", headers=auth_headers)

    assert resp.status_code == 200
    assert resp.json() == {
        "session_id": str(session.id),
        "title": "TPE to NRT?",
        "messages": [
            {"role": "user", "content": "TPE to NRT?"},
            {"role": "assistant", "content": "Flights found"},
        ],
    }


async def test_get_session_of_another_user_is_404(
    client: AsyncClient, auth_headers, db_session: AsyncSession, premium_user
):
    session = ChatSession(user_id=premium_user.id, title="secret", messages=[])
    db_session.add(session)
    await db_session.commit()

    resp = await client.get(f"/api/v1/chat/{session.id}", headers=auth_headers)

    assert resp.status_code == 404
