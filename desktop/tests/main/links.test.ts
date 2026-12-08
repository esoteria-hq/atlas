// Only web and mail links leave Atlas for the user's browser or mail app.
import { describe, expect, it, vi } from "vitest";
import { isDriveFileLink } from "../../src/shared/drive-file-links";
import { fromAtlas } from "./from-atlas";

const heard = new Map<string, (...args: unknown[]) => unknown>();

vi.mock("electron", () => ({
  app: { isPackaged: true },
  ipcMain: {
    handle: () => undefined,
    on: (channel: string, listener: (...args: unknown[]) => unknown) =>
      heard.set(channel, listener),
  },
}));

const { answerLinks, isOutsideLink } = await import("../../src/main/links");

describe("links that leave Atlas", () => {
  it("are web and mail links", () => {
    expect(isOutsideLink("https://meet.example/globex")).toBe(true);
    expect(isOutsideLink("http://example.com")).toBe(true);
    expect(isOutsideLink("mailto:dana@keelmarine.com")).toBe(true);
  });

  it("are never files, scripts or the app's own pages", () => {
    expect(isOutsideLink("file:///etc/passwd")).toBe(false);
    expect(isOutsideLink("javascript:alert(1)")).toBe(false);
    expect(isOutsideLink("atlas://settings")).toBe(false);
  });

  it("are all a window can have main open, however it asks", () => {
    const opened: string[] = [];
    answerLinks(async (url) => void opened.push(url));
    const ask = (channel: string, url: string) => heard.get(channel)?.(fromAtlas(), url);

    for (const url of [
      "https://meet.example/globex",
      "mailto:dana@keelmarine.com",
      "file:///etc/passwd",
      "javascript:alert(1)",
      "atlas://settings",
    ])
      ask("atlas:open-link", url);
    ask("atlas:open-drive-file", "https://docs.google.com/spreadsheets/d/sheet-1/edit");
    ask("atlas:open-drive-file", "https://docs.google.com.lookalike.example/spreadsheets");

    expect(opened).toEqual([
      "https://meet.example/globex",
      "mailto:dana@keelmarine.com",
      "https://docs.google.com/spreadsheets/d/sheet-1/edit",
    ]);
  });
});

describe("a Drive file's link", () => {
  it("is Google's own: Docs, Sheets and Slides, or Drive", () => {
    expect(isDriveFileLink("https://docs.google.com/spreadsheets/d/sheet-1/edit")).toBe(true);
    expect(isDriveFileLink("https://drive.google.com/file/d/file-1/view")).toBe(true);
  });

  it("is the rep's OneDrive or SharePoint, where Excel, Word and PowerPoint open it", () => {
    expect(
      isDriveFileLink(
        "https://contoso-my.sharepoint.com/personal/dana_contoso_com/_layouts/15/Doc.aspx?sourcedoc=%7B1%7D",
      ),
    ).toBe(true);
    expect(isDriveFileLink("https://contoso.sharepoint.com/sites/sales/Shared%20Documents")).toBe(
      true,
    );
    expect(isDriveFileLink("https://onedrive.live.com/personal/abc/_layouts/15/doc.aspx")).toBe(
      true,
    );
    expect(isDriveFileLink("https://1drv.ms/x/c/abc/item")).toBe(true);
  });

  it("is never a look-alike of a OneDrive or SharePoint host", () => {
    expect(isDriveFileLink("https://sharepoint.com/personal/doc")).toBe(false);
    expect(isDriveFileLink("https://contososharepoint.com/personal/doc")).toBe(false);
    expect(isDriveFileLink("https://contoso.sharepoint.com.lookalike.example/doc")).toBe(false);
    expect(isDriveFileLink("https://onedrive.live.com.lookalike.example/doc")).toBe(false);
    expect(isDriveFileLink("https://evil-onedrive.live.com/doc")).toBe(false);
    expect(isDriveFileLink("https://1drv.ms@lookalike.example/x")).toBe(false);
    expect(isDriveFileLink("http://contoso-my.sharepoint.com/personal/doc")).toBe(false);
    expect(isDriveFileLink("https://contoso.sharepoint.com:8443/doc")).toBe(false);
  });

  it("is never another site's, however it is spelled", () => {
    expect(isDriveFileLink("https://docs.google.com.lookalike.example/spreadsheets")).toBe(false);
    expect(isDriveFileLink("https://docs.google.com@lookalike.example/spreadsheets")).toBe(false);
    expect(isDriveFileLink("https://lookalike.example/docs.google.com/spreadsheets")).toBe(false);
    expect(isDriveFileLink("https://mail.google.com/mail/u/0")).toBe(false);
  });

  it("is never plain http, a script or not a link at all", () => {
    expect(isDriveFileLink("http://docs.google.com/spreadsheets/d/sheet-1/edit")).toBe(false);
    expect(isDriveFileLink("javascript:alert('docs.google.com')")).toBe(false);
    expect(isDriveFileLink("docs.google.com/spreadsheets/d/sheet-1/edit")).toBe(false);
  });
});
