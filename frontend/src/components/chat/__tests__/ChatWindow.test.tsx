import { fireEvent, render, screen } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { ChatWindow } from "../ChatWindow";

// jsdom does not implement scrollIntoView (ChatWindow scrolls to the newest message)
Element.prototype.scrollIntoView = vi.fn();

let mockState: Record<string, unknown> = {};

vi.mock("@/hooks/useChat", () => ({
  useChat: () => mockState,
}));

function setState(overrides: Record<string, unknown>) {
  mockState = {
    messages: [],
    isStreaming: false,
    error: null,
    status: null,
    sendMessage: vi.fn(),
    stopStreaming: vi.fn(),
    restoreSession: vi.fn(),
    clearMessages: vi.fn(),
    ...overrides,
  };
}

describe("ChatWindow", () => {
  it("shows a translated intro when empty", () => {
    setState({});
    render(<ChatWindow />);
    expect(screen.getByText("Travel AI Assistant")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Ask me about your travel plans...")).toBeInTheDocument();
  });

  it("shows what the agents are doing while streaming", () => {
    setState({
      isStreaming: true,
      status: ["search", "budget"],
      messages: [
        { id: "1", role: "user", content: "plan", timestamp: "" },
        { id: "2", role: "assistant", content: "", timestamp: "" },
      ],
    });
    render(<ChatWindow />);
    expect(screen.getByRole("status")).toHaveTextContent("Searching flights and hotels");
    expect(screen.getByRole("status")).toHaveTextContent("Estimating the budget");
  });

  it("restores the saved conversation on mount", () => {
    setState({});
    render(<ChatWindow />);
    expect(mockState.restoreSession).toHaveBeenCalledTimes(1);
  });

  it("starts a new chat from the New chat button", () => {
    setState({
      messages: [{ id: "1", role: "user", content: "hi", timestamp: "" }],
    });
    render(<ChatWindow />);
    fireEvent.click(screen.getByRole("button", { name: "New chat" }));
    expect(mockState.clearMessages).toHaveBeenCalledTimes(1);
  });

  it("hides the New chat button while empty or streaming", () => {
    setState({});
    render(<ChatWindow />);
    expect(screen.queryByRole("button", { name: "New chat" })).toBeNull();
  });
});
