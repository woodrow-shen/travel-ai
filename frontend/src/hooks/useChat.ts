"use client";

import { useCallback, useRef } from "react";
import { api } from "@/lib/api";
import { useChatStore } from "@/stores/chat";
import { generateId } from "@/lib/utils";

interface SessionResponse {
  session_id: string;
  title: string | null;
  messages: { role: "user" | "assistant"; content: string }[];
}

/** Parse an SSE data payload; the backend always sends JSON objects. */
function parseData(data: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(data);
    return parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

export function useChat() {
  const messages = useChatStore((s) => s.messages);
  const isStreaming = useChatStore((s) => s.isStreaming);
  const error = useChatStore((s) => s.error);
  const tripId = useChatStore((s) => s.tripId);
  const sessionId = useChatStore((s) => s.sessionId);
  const status = useChatStore((s) => s.status);
  const addUserMessage = useChatStore((s) => s.addUserMessage);
  const startAssistantMessage = useChatStore((s) => s.startAssistantMessage);
  const appendToAssistantMessage = useChatStore((s) => s.appendToAssistantMessage);
  const finishStreaming = useChatStore((s) => s.finishStreaming);
  const setError = useChatStore((s) => s.setError);
  const setTripId = useChatStore((s) => s.setTripId);
  const setSessionId = useChatStore((s) => s.setSessionId);
  const setStatus = useChatStore((s) => s.setStatus);
  const clearMessages = useChatStore((s) => s.clearMessages);

  const abortRef = useRef<AbortController | null>(null);

  const sendMessage = useCallback(
    (content: string) => {
      if (isStreaming || !content.trim()) return;

      addUserMessage(content);
      const assistantId = startAssistantMessage();

      // SSE events from POST /chat:
      //   text   {"content": "<chunk>"}   streamed answer
      //   status {"agents": ["search"]}   specialists at work (progress only)
      //   done   {"session_id": "<id>"}   send it back to continue the conversation
      abortRef.current = api.streamSSE(
        "/chat",
        {
          message: content,
          trip_id: tripId ?? undefined,
          session_id: sessionId ?? undefined,
        },
        (event) => {
          const data = parseData(event.data);
          switch (event.type) {
            case "text":
              if (typeof data?.content === "string") {
                setStatus(null);
                appendToAssistantMessage(assistantId, data.content);
              }
              break;
            case "status":
              if (Array.isArray(data?.agents)) {
                setStatus(data.agents.filter((a): a is string => typeof a === "string"));
              }
              break;
            case "done":
              if (typeof data?.session_id === "string") {
                setSessionId(data.session_id);
              }
              finishStreaming();
              break;
            case "error":
              setError(typeof data?.detail === "string" ? data.detail : event.data);
              break;
          }
        },
        (error) => {
          const message =
            error && typeof error === "object" && "detail" in error
              ? (error as { detail: string }).detail
              : "Chat connection failed. Please try again.";
          setError(message);
        },
        () => {
          finishStreaming();
        }
      );
    },
    [
      isStreaming,
      tripId,
      sessionId,
      addUserMessage,
      startAssistantMessage,
      appendToAssistantMessage,
      finishStreaming,
      setError,
      setSessionId,
      setStatus,
    ]
  );

  /** Load the saved session's messages after a page reload. */
  const restoreSession = useCallback(async () => {
    const { sessionId: savedId, messages: current } = useChatStore.getState();
    if (!savedId || current.length > 0) return;
    try {
      const session = await api.get<SessionResponse>(`/chat/${savedId}`);
      // The user may have started typing meanwhile: never overwrite a live conversation
      const state = useChatStore.getState();
      if (state.sessionId !== savedId || state.messages.length > 0) return;
      state.setMessages(
        session.messages.map((m) => ({
          id: generateId(),
          role: m.role,
          content: m.content,
          timestamp: "",
        }))
      );
    } catch {
      // Gone (404) or belongs to another account: start fresh
      if (useChatStore.getState().sessionId === savedId) setSessionId(null);
    }
  }, [setSessionId]);

  const stopStreaming = useCallback(() => {
    abortRef.current?.abort();
    finishStreaming();
  }, [finishStreaming]);

  return {
    messages,
    isStreaming,
    error,
    tripId,
    status,
    sendMessage,
    stopStreaming,
    restoreSession,
    setTripId,
    clearMessages,
  };
}
