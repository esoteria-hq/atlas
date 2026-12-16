// Closing what a streaming reply has opened but not yet closed, so its markdown reads as it will
// once finished.
import { describe, expect, it } from "vitest";
import { repairStreaming } from "../../src/renderer/components/markdown-repair";

describe("repairing a reply's markdown while it streams", () => {
  it("leaves finished markdown exactly as it is", () => {
    const done = "Two deals:\n\n- **Acme** renews\n- See [the CRM](https://crm.example.com).\n";
    expect(repairStreaming(done)).toBe(done);
  });

  it("closes bold, italics and strikethrough the words are still inside", () => {
    expect(repairStreaming("Acme **renews in Mar")).toBe("Acme **renews in Mar**");
    expect(repairStreaming("Acme *mostly")).toBe("Acme *mostly*");
    expect(repairStreaming("Globex is ~~stall")).toBe("Globex is ~~stall~~");
    expect(repairStreaming("**Acme** and *Glo")).toBe("**Acme** and *Glo*");
  });

  it("drops a marker that nothing follows yet, rather than showing it", () => {
    expect(repairStreaming("Acme renews **")).toBe("Acme renews ");
    expect(repairStreaming("Acme renews ** ")).toBe("Acme renews ");
  });

  it("closes before trailing spaces, which would keep the closer from counting", () => {
    expect(repairStreaming("Acme **renews ")).toBe("Acme **renews**");
  });

  it("shows a link's words until the whole link has arrived", () => {
    expect(repairStreaming("Notes in [the CR")).toBe("Notes in the CR");
    expect(repairStreaming("Notes in [the CRM](https://crm.exa")).toBe("Notes in the CRM");
  });

  it("closes inline code and a code fence, and repairs nothing inside them", () => {
    expect(repairStreaming("Run `sync --a")).toBe("Run `sync --a`");
    expect(repairStreaming("Run:\n\n```\natlas **sync")).toBe("Run:\n\n```\natlas **sync\n```");
    expect(repairStreaming("Run `a ** b` then **go")).toBe("Run `a ** b` then **go**");
  });

  it("closes a tilde fence with tildes, and repairs nothing inside it", () => {
    expect(repairStreaming("Run:\n\n~~~\natlas **sync")).toBe("Run:\n\n~~~\natlas **sync\n~~~");
    expect(repairStreaming("~~~\n```\nstill code")).toBe("~~~\n```\nstill code\n~~~");
    expect(repairStreaming("~~~\ncode\n~~~\nThen **go")).toBe("~~~\ncode\n~~~\nThen **go**");
  });

  it("keeps a longer fence open through a shorter one, and closes it with its own run", () => {
    expect(repairStreaming("````\n```\ninner")).toBe("````\n```\ninner\n````");
  });

  it("counts a list's bullet star as a bullet, not italics", () => {
    expect(repairStreaming("Deals:\n\n* Acme\n* Glo")).toBe("Deals:\n\n* Acme\n* Glo");
  });

  it("closes an unclosed display math block while streaming and ignores prose markers inside it", () => {
    expect(repairStreaming("Formula:\n\n$$\nx^2 + y^2")).toBe("Formula:\n\n$$\nx^2 + y^2\n$$");
    expect(repairStreaming("Formula:\n\n$$\nx^2 + y^2\n")).toBe("Formula:\n\n$$\nx^2 + y^2\n$$");
    expect(repairStreaming("$$\na * b")).toBe("$$\na * b\n$$");
    expect(repairStreaming("$$$\na * b")).toBe("$$$\na * b\n$$$");
    expect(repairStreaming("$$\na * b\n$$\nThen **go")).toBe("$$\na * b\n$$\nThen **go**");
  });

  it("closes an unclosed single-line display math expression without mangling finished math", () => {
    expect(repairStreaming("$$\\text{NRR} = (1 + e")).toBe("$$\\text{NRR} = (1 + e$$");
    expect(repairStreaming("$$a * b$$ and **go")).toBe("$$a * b$$ and **go**");
    expect(repairStreaming("$$\nx^2 + y^2\n$$\n")).toBe("$$\nx^2 + y^2\n$$\n");
    expect(repairStreaming("$$x^2 + y^2$$")).toBe("$$x^2 + y^2$$");
  });

  it("ignores display math delimiters inside code fences and inline code", () => {
    expect(repairStreaming("```tex\n$$\nx^2")).toBe("```tex\n$$\nx^2\n```");
    expect(repairStreaming("```tex\n$$\n```\nThen **go")).toBe("```tex\n$$\n```\nThen **go**");
    expect(repairStreaming("Use `$$` then **go")).toBe("Use `$$` then **go**");
  });
});
