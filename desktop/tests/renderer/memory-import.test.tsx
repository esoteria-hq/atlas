import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { MemoryImportDrawer } from "../../src/renderer/app/memory/MemoryImportDrawer";
import type { EngineClient } from "../../src/shared/engine-client";

describe("MemoryImportDrawer", () => {
  it("previews parsed items, blocks scrubbed/forgotten rows, and commits selected items", async () => {
    const request = vi.fn().mockResolvedValue({
      ready_count: 1,
      protected_count: 2,
      items: [
        {
          id: "a1",
          target: "preferences",
          text: "Always keep replies concise.",
          status: "ready",
          note: null,
          person_name: null,
          obfuscated_secret: false,
        },
        {
          id: "b2",
          target: "business",
          text: "Backup card [REDACTED]",
          status: "scrubbed",
          note: "Hidden-Unicode payment card or secret scrubbed and blocked from memory.",
          person_name: null,
          obfuscated_secret: true,
        },
        {
          id: "c3",
          target: "preferences",
          text: "Weekly crypto newsletter",
          status: "forgotten",
          note: "Matches a topic you asked Atlas to forget.",
          person_name: null,
          obfuscated_secret: false,
        },
      ],
    });
    const once = vi.fn().mockResolvedValue({
      answer: {
        imported: 1,
        skipped_forgotten: 0,
        skipped_secret: 0,
        skipped_duplicate: 0,
        rolodex_added: 0,
      },
    });
    const fakeEngine = { request, once } as unknown as EngineClient;
    const onClose = vi.fn();
    const client = new QueryClient();

    render(
      <QueryClientProvider client={client}>
        <EngineContext.Provider value={fakeEngine}>
          <MemoryImportDrawer onClose={onClose} />
        </EngineContext.Provider>
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Claude" }));
    fireEvent.change(screen.getByLabelText("Memory export text"), {
      target: { value: "- Always keep replies concise." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Review import" }));

    await waitFor(() => {
      expect(screen.getByText("Obfuscated secret scrubbed")).toBeTruthy();
      expect(screen.getByText("Previously forgotten")).toBeTruthy();
    });

    const readyCheckbox = screen.getByLabelText("Import: Always keep replies concise.");
    const scrubbedCheckbox = screen.getByLabelText("Import: Backup card [REDACTED]");
    expect((readyCheckbox as HTMLInputElement).checked).toBe(true);
    expect((scrubbedCheckbox as HTMLInputElement).disabled).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Import selected (1)" }));

    await waitFor(() => {
      expect(once).toHaveBeenCalledWith("memory.import_commit", {
        source: "claude",
        items: [
          {
            target: "preferences",
            text: "Always keep replies concise.",
            person_name: null,
          },
        ],
      });
      expect(onClose).toHaveBeenCalledTimes(1);
    });
  });
});
