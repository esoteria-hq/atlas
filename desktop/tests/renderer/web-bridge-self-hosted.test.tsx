// Self-hosted web UI detection in webBridge().
import { afterEach, describe, expect, it } from "vitest";
import { webBridge } from "../../web/bridge";

afterEach(() => {
  document.querySelector('meta[name="atlas-self-hosted"]')?.remove();
});

describe("webBridge self-hosted detection", () => {
  it("marks connection as selfHosted only when the atlas-self-hosted meta tag is present", async () => {
    const hosted = await webBridge().connection();
    expect(hosted?.selfHosted).toBeUndefined();

    const meta = document.createElement("meta");
    meta.name = "atlas-self-hosted";
    meta.content = "1";
    document.head.appendChild(meta);

    const selfHosted = await webBridge().connection();
    expect(selfHosted?.selfHosted).toBe(true);
    expect(selfHosted?.serverUrl).toBe(location.origin);
    expect(selfHosted?.token).toBe("");
  });
});
