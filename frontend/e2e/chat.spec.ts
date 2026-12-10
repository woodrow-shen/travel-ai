import { test, expect } from "@playwright/test";
import { setupAuthenticated } from "./helpers";

/** Build an SSE body in the backend's format (see backend/app/api/v1/chat.py). */
function sse(events: Array<[string, unknown]>): string {
  return events
    .map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
    .join("");
}

test.describe("Chat page", () => {
  test.beforeEach(async ({ page }) => {
    await setupAuthenticated(page);
  });

  test("streams the answer and continues the same conversation", async ({ page }) => {
    const requests: Array<Record<string, unknown>> = [];
    await page.route("**/api/chat", async (route) => {
      requests.push(route.request().postDataJSON());
      const reply = requests.length === 1 ? "Flights from TPE to NRT start at NT$5,767." : "Osaka too.";
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: sse([
          ["status", { agents: ["search"] }],
          ["text", { content: reply }],
          ["done", { session_id: "session-1" }],
        ]),
      });
    });

    await page.goto("/chat");
    await expect(page.getByText("Travel AI Assistant")).toBeVisible();

    const input = page.getByLabel("Chat message input");
    await input.fill("Flights from Taipei to Tokyo?");
    await input.press("Enter");

    await expect(page.getByText("Flights from TPE to NRT start at NT$5,767.")).toBeVisible();
    // The raw SSE JSON must never reach the chat bubble
    await expect(page.getByText('{"content"')).toHaveCount(0);
    expect(requests[0].session_id).toBeUndefined();

    await input.fill("And Osaka?");
    await input.press("Enter");
    await expect(page.getByText("Osaka too.")).toBeVisible();
    expect(requests[1]).toMatchObject({ message: "And Osaka?", session_id: "session-1" });
  });

  test("restores the conversation after a reload and starts over on New chat", async ({ page }) => {
    const requests: Array<Record<string, unknown>> = [];
    await page.route("**/api/chat", async (route) => {
      requests.push(route.request().postDataJSON());
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: sse([
          ["text", { content: "Flights found." }],
          ["done", { session_id: "session-1" }],
        ]),
      });
    });
    await page.route("**/api/chat/session-1", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          session_id: "session-1",
          title: "TPE to NRT?",
          messages: [
            { role: "user", content: "TPE to NRT?" },
            { role: "assistant", content: "Flights found." },
          ],
        }),
      })
    );

    await page.goto("/chat");
    const input = page.getByLabel("Chat message input");
    await input.fill("TPE to NRT?");
    await input.press("Enter");
    await expect(page.getByText("Flights found.")).toBeVisible();

    await page.reload();
    await expect(page.getByText("TPE to NRT?")).toBeVisible();
    await expect(page.getByText("Flights found.")).toBeVisible();

    await input.fill("And Osaka?");
    await input.press("Enter");
    await expect.poll(() => requests.length).toBe(2);
    expect(requests[1]).toMatchObject({ message: "And Osaka?", session_id: "session-1" });

    await page.getByRole("button", { name: "New chat" }).click();
    await expect(page.getByText("Travel AI Assistant")).toBeVisible();
    await input.fill("Fresh start");
    await input.press("Enter");
    await expect.poll(() => requests.length).toBe(3);
    expect(requests[2].session_id).toBeUndefined();
  });

  test("is reachable from the header", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("link", { name: "Chat" }).first().click();
    await expect(page).toHaveURL(/\/chat$/);
  });
});
