// Safe external web links inside the user's chat bubble.
import { describe, expect, it } from "vitest";
import { splitBubbleLinks } from "../../src/renderer/app/session/bubble-links";

const joinBack = (input: string) =>
  splitBubbleLinks(input)
    .map((part) => (part.kind === "link" ? part.label : part.text))
    .join("");

describe("splitBubbleLinks", () => {
  it("returns plain text unchanged when there are no web links", () => {
    expect(splitBubbleLinks("")).toEqual([]);
    expect(splitBubbleLinks("How is Acme doing?")).toEqual([
      { kind: "text", text: "How is Acme doing?" },
    ]);
  });

  it("linkifies https, http, and standalone www URLs", () => {
    expect(
      splitBubbleLinks(
        "Read https://www.langchain.com/blog/building-persistent-agents and http://localhost:3000/api or www.example.com/docs?q=1",
      ),
    ).toEqual([
      { kind: "text", text: "Read " },
      {
        kind: "link",
        label: "https://www.langchain.com/blog/building-persistent-agents",
        href: "https://www.langchain.com/blog/building-persistent-agents",
      },
      { kind: "text", text: " and " },
      {
        kind: "link",
        label: "http://localhost:3000/api",
        href: "http://localhost:3000/api",
      },
      { kind: "text", text: " or " },
      {
        kind: "link",
        label: "www.example.com/docs?q=1",
        href: "https://www.example.com/docs?q=1",
      },
    ]);
  });

  it("strips trailing sentence punctuation while keeping balanced URL parentheses", () => {
    expect(splitBubbleLinks("Check https://example.com/a.")).toEqual([
      { kind: "text", text: "Check " },
      { kind: "link", label: "https://example.com/a", href: "https://example.com/a" },
      { kind: "text", text: "." },
    ]);

    expect(
      splitBubbleLinks("See (https://en.wikipedia.org/wiki/Atlas_(mythology)), right?"),
    ).toEqual([
      { kind: "text", text: "See (" },
      {
        kind: "link",
        label: "https://en.wikipedia.org/wiki/Atlas_(mythology)",
        href: "https://en.wikipedia.org/wiki/Atlas_(mythology)",
      },
      { kind: "text", text: "), right?" },
    ]);

    expect(splitBubbleLinks('Quoted "https://example.com/q?x=1!" and <https://a.co/b>.')).toEqual([
      { kind: "text", text: 'Quoted "' },
      { kind: "link", label: "https://example.com/q?x=1", href: "https://example.com/q?x=1" },
      { kind: "text", text: '!" and <' },
      { kind: "link", label: "https://a.co/b", href: "https://a.co/b" },
      { kind: "text", text: ">." },
    ]);
  });

  it("preserves newlines across multiline messages", () => {
    const input = "First:\nhttps://a.example/1\nSecond:\nwww.b.example/2";
    expect(splitBubbleLinks(input)).toEqual([
      { kind: "text", text: "First:\n" },
      { kind: "link", label: "https://a.example/1", href: "https://a.example/1" },
      { kind: "text", text: "\nSecond:\n" },
      { kind: "link", label: "www.b.example/2", href: "https://www.b.example/2" },
    ]);
    expect(joinBack(input)).toBe(input);
  });

  it("never linkifies unsafe schemes, emails, invalid hosts, or markdown", () => {
    const input =
      "Try javascript:alert(1), file:///etc/passwd, data:text/html,hi, #atlas/home, user@www.example.com, mywww.example.com, https://, www., www.foo, and **bold**.";
    expect(splitBubbleLinks(input)).toEqual([{ kind: "text", text: input }]);
    expect(joinBack(input)).toBe(input);
  });
});
