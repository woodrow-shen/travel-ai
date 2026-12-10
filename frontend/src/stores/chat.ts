import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { ChatMessage } from "@/types";
import { generateId } from "@/lib/utils";

interface ChatState {
  messages: ChatMessage[];
  isStreaming: boolean;
  error: string | null;
  tripId: string | null;
  /** Server chat session; sent back so Claude sees the earlier turns */
  sessionId: string | null;
  /** Specialist agents currently working (from `status` events), or null */
  status: string[] | null;

  addUserMessage: (content: string) => string;
  startAssistantMessage: () => string;
  appendToAssistantMessage: (id: string, chunk: string) => void;
  finishStreaming: () => void;
  setError: (error: string | null) => void;
  setTripId: (tripId: string | null) => void;
  setSessionId: (sessionId: string | null) => void;
  setStatus: (status: string[] | null) => void;
  /** Replace the message list (restoring a saved session) */
  setMessages: (messages: ChatMessage[]) => void;
  clearMessages: () => void;
}

// Only the session id is saved to localStorage: the messages live on the server
// (GET /chat/{id}) and are loaded again after a page reload.
export const useChatStore = create<ChatState>()(
  persist(
    (set) => ({
  messages: [],
  isStreaming: false,
  error: null,
  tripId: null,
  sessionId: null,
  status: null,

  addUserMessage: (content) => {
    const id = generateId();
    const message: ChatMessage = {
      id,
      role: "user",
      content,
      timestamp: new Date().toISOString(),
    };
    set((state) => ({
      messages: [...state.messages, message],
      error: null,
    }));
    return id;
  },

  startAssistantMessage: () => {
    const id = generateId();
    const message: ChatMessage = {
      id,
      role: "assistant",
      content: "",
      timestamp: new Date().toISOString(),
    };
    set((state) => ({
      messages: [...state.messages, message],
      isStreaming: true,
    }));
    return id;
  },

  appendToAssistantMessage: (id, chunk) =>
    set((state) => ({
      messages: state.messages.map((m) =>
        m.id === id ? { ...m, content: m.content + chunk } : m
      ),
    })),

  finishStreaming: () => set({ isStreaming: false, status: null }),

  setError: (error) => set({ error, isStreaming: false, status: null }),

  setTripId: (tripId) => set({ tripId }),

  setSessionId: (sessionId) => set({ sessionId }),

  setStatus: (status) => set({ status }),

  setMessages: (messages) => set({ messages }),

  clearMessages: () => set({ messages: [], error: null, sessionId: null, status: null }),
    }),
    {
      name: "travel-ai-chat",
      partialize: (state) => ({ sessionId: state.sessionId }),
    }
  )
);
