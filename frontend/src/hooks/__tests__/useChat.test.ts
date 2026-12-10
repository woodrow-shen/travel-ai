import { renderHook, act, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { useChat } from "../useChat";
import { useChatStore } from "@/stores/chat";

type OnEvent = (event: { type: string; data: string }) => void;

vi.mock("@/lib/api", () => ({
  api: { streamSSE: vi.fn(), get: vi.fn() },
}));

import { api } from "@/lib/api";

/** Capture the SSE callbacks of the last streamSSE call. */
function lastStream() {
  const calls = vi.mocked(api.streamSSE).mock.calls;
  const [path, body, onEvent, , onDone] = calls[calls.length - 1];
  return { path, body: body as Record<string, unknown>, onEvent: onEvent as OnEvent, onDone };
}

describe("useChat", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useChatStore.setState({
      messages: [],
      isStreaming: false,
      error: null,
      tripId: null,
      sessionId: null,
      status: null,
    });
  });

  it("appends the content of text events, not the raw JSON", () => {
    const { result } = renderHook(() => useChat());
    act(() => result.current.sendMessage("TPE to NRT?"));
    const { onEvent } = lastStream();

    act(() => {
      onEvent({ type: "text", data: JSON.stringify({ content: "Flights " }) });
      onEvent({ type: "text", data: JSON.stringify({ content: "found" }) });
    });

    const assistant = result.current.messages.find((m) => m.role === "assistant");
    expect(assistant?.content).toBe("Flights found");
  });

  it("shows status while agents work and clears it when text arrives", () => {
    const { result } = renderHook(() => useChat());
    act(() => result.current.sendMessage("plan a trip"));
    const { onEvent } = lastStream();

    act(() => onEvent({ type: "status", data: JSON.stringify({ agents: ["search", "budget"] }) }));
    expect(result.current.status).toEqual(["search", "budget"]);
    const assistant = result.current.messages.find((m) => m.role === "assistant");
    expect(assistant?.content).toBe("");

    act(() => onEvent({ type: "text", data: JSON.stringify({ content: "Here" }) }));
    expect(result.current.status).toBeNull();
  });

  it("remembers the session id from done and sends it with the next message", () => {
    const { result } = renderHook(() => useChat());
    act(() => result.current.sendMessage("first"));
    expect(lastStream().body.session_id).toBeUndefined();

    act(() => {
      lastStream().onEvent({ type: "done", data: JSON.stringify({ session_id: "s-1" }) });
    });
    expect(result.current.isStreaming).toBe(false);

    act(() => result.current.sendMessage("second"));
    expect(lastStream().body).toMatchObject({ message: "second", session_id: "s-1" });
  });

  it("starts a new conversation after clearMessages", () => {
    const { result } = renderHook(() => useChat());
    act(() => result.current.sendMessage("first"));
    act(() => {
      lastStream().onEvent({ type: "done", data: JSON.stringify({ session_id: "s-1" }) });
    });
    act(() => result.current.clearMessages());

    act(() => result.current.sendMessage("again"));
    expect(lastStream().body.session_id).toBeUndefined();
  });

  it("keeps the session id in localStorage so a reload can continue", () => {
    const { result } = renderHook(() => useChat());
    act(() => result.current.sendMessage("first"));
    act(() => {
      lastStream().onEvent({ type: "done", data: JSON.stringify({ session_id: "s-1" }) });
    });

    const saved = JSON.parse(localStorage.getItem("travel-ai-chat") ?? "{}");
    expect(saved.state).toEqual({ sessionId: "s-1" });
  });

  it("restores the messages of the saved session", async () => {
    useChatStore.setState({ sessionId: "s-1" });
    vi.mocked(api.get).mockResolvedValue({
      session_id: "s-1",
      title: "TPE",
      messages: [
        { role: "user", content: "TPE to NRT?" },
        { role: "assistant", content: "Flights found" },
      ],
    });
    const { result } = renderHook(() => useChat());

    await act(() => result.current.restoreSession());

    expect(api.get).toHaveBeenCalledWith("/chat/s-1");
    expect(result.current.messages.map((m) => [m.role, m.content])).toEqual([
      ["user", "TPE to NRT?"],
      ["assistant", "Flights found"],
    ]);
  });

  it("forgets a saved session the server no longer has", async () => {
    useChatStore.setState({ sessionId: "gone" });
    vi.mocked(api.get).mockRejectedValue({ detail: "Chat session not found", status_code: 404 });
    const { result } = renderHook(() => useChat());

    await act(() => result.current.restoreSession());

    await waitFor(() => expect(useChatStore.getState().sessionId).toBeNull());
    expect(result.current.error).toBeNull();
  });

  it("does not restore when there is no saved session", async () => {
    const { result } = renderHook(() => useChat());
    await act(() => result.current.restoreSession());
    expect(api.get).not.toHaveBeenCalled();
  });
});
