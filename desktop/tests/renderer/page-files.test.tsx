// Scoped in-pane file chooser upload and downloads strip for Atlas's Chrome.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { drawn } from "./fake-screen-view";
import { engineDoes, openSessionPage } from "./open-session";

describe("Atlas's browser in-pane file uploads and downloads", () => {
  it("opens the file chooser modal to upload a file and saves completed downloads", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Open upload page{Enter}");
    const run = await engine.nextRun();
    engine.cloud.browser = "atlas_chrome";
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the browser",
        page_title: "Upload",
        page_url: "https://acme.com/upload",
        held_by: "atlas",
        route: "cloud",
        lifecycle: "ready",
      }),
    );

    const sidePane = () => screen.getByRole("complementary", { name: "Atlas's browser" });
    await waitFor(() => expect(drawn).toHaveLength(1));
    await user.click(within(sidePane()).getByRole("button", { name: "Take over" }));
    await waitFor(() =>
      expect(within(sidePane()).getByRole("button", { name: "Hand back" })).toBeVisible(),
    );
    const view = drawn.at(-1);
    if (!view) throw new Error("Expected page view");

    await engineDoes(() => view.fileChooser({ multiple: false, open: true }));
    const modal = within(
      within(sidePane()).getByRole("dialog", { name: "Choose a file to upload" }),
    );
    const fileInput = modal.getByLabelText("Select file") as HTMLInputElement;
    const file = new File(["hello-atlas"], "report.txt", { type: "text/plain" });
    fireEvent.change(fileInput, { target: { files: [file] } });
    await waitFor(() => expect(view.uploads).toHaveLength(1));
    expect(view.uploads[0]?.name).toBe("report.txt");
    expect(new TextDecoder().decode(view.uploads[0]?.data)).toBe("hello-atlas");

    await engineDoes(() =>
      view.downloads([
        { id: "d1", name: "invoice.pdf", state: "completed", received: 42, total: 42 },
        { id: "d2", name: "archive.zip", state: "progressing", received: 10, total: 100 },
      ]),
    );
    const downloads = within(within(sidePane()).getByRole("region", { name: "Downloads" }));
    expect(downloads.getByText("invoice.pdf")).toBeVisible();
    expect(downloads.getByText("Downloading…")).toBeVisible();
    await user.click(downloads.getByRole("button", { name: "Save invoice.pdf" }));
    expect(view.savedDownloads).toEqual(["d1"]);

    await engineDoes(() => view.media({ hasMedia: true, playing: true, muted: false }));
    await user.click(within(sidePane()).getByRole("button", { name: "Mute media" }));
    await user.click(within(sidePane()).getByRole("button", { name: "Pause media" }));
    expect(view.mediaActions).toEqual(["toggle_mute", "toggle_play"]);
    expect(within(sidePane()).getByRole("button", { name: "Sound in window" })).toBeVisible();
  });
});
