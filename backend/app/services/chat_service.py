import logging
import re
from collections.abc import AsyncGenerator
from typing import Any

from app.agents.coordinator import CoordinatorAgent
from app.i18n import t

logger = logging.getLogger(__name__)

# Turns of history sent to Claude (user + assistant messages). Bounds token cost.
MAX_HISTORY_MESSAGES = 20

# Coordinator tool name -> specialist agent name (shown to the user as progress)
_DISPATCH_AGENTS = {
    "dispatch_search": "search",
    "dispatch_price": "price",
    "dispatch_recommend": "recommend",
    "dispatch_itinerary": "itinerary",
    "dispatch_budget": "budget",
}

_TOOL_MARKER = re.compile(r"^\[Tools used: [^\]]*\]\n")


def display_history(messages: list) -> list[dict]:
    """Stored history as the user saw it: text turns without the tools-used marker."""
    return [
        {"role": m["role"], "content": _TOOL_MARKER.sub("", m["content"], count=1)}
        for m in messages
        if isinstance(m, dict)
        and m.get("role") in ("user", "assistant")
        and isinstance(m.get("content"), str)
    ]


def _clean_history(history: list) -> list[dict]:
    """Keep plain-text user/assistant turns only, newest last, starting with a user turn.

    Stored history holds text only: tool calls and results are large and are
    re-fetched when needed, so they are not replayed to Claude.
    """
    turns = [
        {"role": m["role"], "content": m["content"]}
        for m in history
        if isinstance(m, dict)
        and m.get("role") in ("user", "assistant")
        and isinstance(m.get("content"), str)
        and m["content"].strip()
    ]
    turns = turns[-MAX_HISTORY_MESSAGES:]
    while turns and turns[0]["role"] != "user":
        turns.pop(0)
    return turns


def _status_for(tool: dict) -> dict | None:
    name = tool.get("name", "")
    if name == "dispatch_parallel":
        tasks = (tool.get("input") or {}).get("tasks") or []
        agents = [t["agent"] for t in tasks if isinstance(t, dict) and t.get("agent")]
        return {"agents": agents} if agents else None
    agent = _DISPATCH_AGENTS.get(name)
    return {"agents": [agent]} if agent else None


class ChatService:
    def __init__(self, locale: str = "zh-TW"):
        self.coordinator = CoordinatorAgent(locale=locale)
        # Updated after a successful reply; persist it as the session's messages
        self.history: list[dict] = []

    async def stream_response(
        self, message: str, history: list
    ) -> AsyncGenerator[tuple[str, Any], None]:
        """Stream the coordinator's reply.

        Yields ``("text", chunk)`` as Claude writes and ``("status", {"agents"})``
        when specialists are dispatched. On success ``self.history`` holds the
        previous turns plus this exchange; on failure it is left unchanged.
        """
        previous = _clean_history(history)
        self.history = previous
        messages = [*previous, {"role": "user", "content": message}]

        reply: list[str] = []
        tools_used: list[str] = []
        try:
            async for kind, data in self.coordinator.run_stream(messages):
                if kind == "text":
                    reply.append(data)
                    yield "text", data
                elif kind == "tool":
                    if data.get("name") and data["name"] not in tools_used:
                        tools_used.append(data["name"])
                    status = _status_for(data)
                    if status:
                        yield "status", status
        except Exception:
            logger.exception("Error in chat stream")
            yield "text", t("chat.error", locale=self.coordinator.locale)
            return

        answer = "".join(reply).strip()
        if answer:
            # Tool calls are not stored (too large), so record which tools produced
            # this reply; otherwise Claude later assumes the earlier figures were invented.
            if tools_used:
                answer = f"[Tools used: {', '.join(tools_used)}]\n{answer}"
            self.history = [*messages, {"role": "assistant", "content": answer}]
