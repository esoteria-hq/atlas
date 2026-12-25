// A reply drawn block by block while it streams is, at every cut, what its whole text draws.
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Markdown } from "../../src/renderer/components/markdown";
import { repairStreaming } from "../../src/renderer/components/markdown-repair";

/** The page as nodes to compare: React leaves an empty `style` where it took the last one away. */
function drawn(container: HTMLElement): Node {
  const page = container.cloneNode(true) as HTMLElement;
  for (const element of page.querySelectorAll('[style=""]')) element.removeAttribute("style");
  page.normalize();
  return page;
}

function expectWhole(container: HTMLElement, text: string): void {
  const { container: other, unmount } = render(<Markdown text={text} />);
  const whole = drawn(other);
  const html = other.innerHTML;
  unmount();
  if (!drawn(container).isEqualNode(whole)) {
    expect({ text, html: container.innerHTML }).toEqual({ text, html });
    throw new Error(`drawn differently: ${JSON.stringify(text)}`);
  }
}

/** Streams `text` in steps, holding each cut, and the finished reply, to the whole text's page. */
function streamsAsWhole(text: string, step = 1): void {
  const { container, rerender, unmount } = render(<Markdown text="" streaming />);
  for (let end = step; end < text.length + step; end += step) {
    const cut = repairStreaming(text.slice(0, end));
    rerender(<Markdown text={cut} streaming />);
    expectWhole(container, cut);
  }
  rerender(<Markdown text={text} streaming={false} />);
  expectWhole(container, text);
  unmount();
}

const CASES: Record<string, string> = {
  "nested lists": "Start\n\n- a\n  - b\n    1. c\n\n       more c\n  - d\n\n- e\n\nEnd\n",
  "a list that turns loose late": "- a\n- b\n- c\n\n- d\n\n  second words of d\n\nAfter\n",
  "a numbered list that goes on after a blank line": "1. a\n\n2. b\n\n10. c\n\n2 words\n\n3) d\n",
  "words that look like a list's next item":
    "- a\n\n-b\n\n* a\n\n**b** c\n\n1. a\n\n1.5 is a number\n",
  "a list that changes its marker, and rules": "- a\n\n* b\n\n+ c\n\n- - -\n\n***\n\n- d\n",
  tables:
    "| A | B |\n| --- | ---: |\n| 1 | 2 |\n\n| C |\n| - |\n| 3 |\nlazy row\n\nwords\n| D | E |\n| - | - |\n| 4 | 5 |\n",
  "a fence inside a list":
    "- a\n\n  ```\n  x = 1\n\n  y = 2\n  ```\n\n- b\n\n```\nout\n\n- not a list\n```\n\nEnd\n",
  "a fence that never closes, and longer ones":
    "````\na\n\n```\n\nb\n````\n\n~~~\nc\n\n```\n\nd\n~~~~\n\n```\ne\n\nf\n\ng",
  "quotes with lazy lines": "> a\nlazy\n\n> b\n>\n> - c\nlazy\n\n    code\n\n> ```\n> d\n\nafter\n",
  "headings underlined": "Title\n===\n\nTwo\nlines\n---\n\n- a\n---\n\npara\n\n---\n\nEnd\n",
  footnotes:
    "One[^1] and two[^b].\n\nMore words.\n\n[^1]: First.\n\n    Its second paragraph.\n\n[^b]: Second.\n\nEnd[^1]\n",
  "a link's definition that arrives late":
    "See [the plan] and [this][x].\n\nWords.\n\n[the plan]: https://a.example\n\n[x]: https://b.example 'B'\n\nEnd\n",
  "definitions inside a quote and a list":
    "See [a] and [b] and [c d].\n\n> [a]: https://a.example\n\n- [b]: https://b.example\n\n1. > [c\nd]: https://c.example\n\nEnd\n",
  "raw HTML over blank lines":
    "a\n\n<!-- one\n\ntwo -->\n\n<div>\n\n**in**\n\n</div>\n\n<pre>\n\n- x\n\n</pre>\n\nEnd <b>x</b>\n",
  maths:
    "Cost $5 and $x^2$.\n\n$$\na\n\n+ b\n$$\n\n\\[ c\n\n= d \\]\n\nThen \\(e\\) or $6.\n\n- $$f$$\n\nEnd\n",
  "indented code":
    "a\n\n    one\n\n    two\n\n\n    three\n\nb\n\n- c\n\n      in c\n\n  d\n\n e\n",
  "lists right after indented code":
    "    a\n\n- \n\n    b\n\n2. c\n\n- d\n\n      e\n\n* \n\nf\n\n+ \n\n    g\n1. \n\nh\n",
  "emoji and a byte-order mark":
    "\u{1F600} a\n\n\u{1F469}\u200D\u{1F4BB} b\n\n\uFEFF```\nc\n\n- d\n\n\uFEFF- e\n\nf\n",
  "right-to-left words":
    "# \u0645\u0631\u062d\u0628\u0627\n\n- \u0623\u0647\u0644\u0627\n\n1. \u05e9\u05dc\u05d5\u05dd\n\n\u05e9\u05dc\u05d5\u05dd **\u05e2\u05d5\u05dc\u05dd**\n",
  "blank starts and spaces for blank lines":
    "\n\n  \n a\n \t\n  b\n\u00a0\nc\n\n\n\n\nd\n\u00a0\n\ne",
  "marks left open in an earlier block": "a **b\n\nc *d\n\n`e\n\nf ~~g\n\n- h\n",
};

describe("a streaming reply's blocks", () => {
  for (const [name, text] of Object.entries(CASES)) {
    it(`draw as the whole does at every cut: ${name}`, () => {
      streamsAsWhole(text);
      streamsAsWhole(text.replaceAll("\n", "\r\n"), 3);
    });
  }

  it("draw as the whole does for pieces of markdown in any order", () => {
    const pieces = Object.values(CASES)
      .flatMap((text) => text.split(/(?<=\n)/))
      .concat("\n", "\n", "\n", "  ", "    ", "- ", "> ", "1. ");
    let seed = 7;
    const next = (below: number) => {
      seed = (seed * 48271) % 2147483647;
      return seed % below;
    };
    for (let reply = 0; reply < 12; reply += 1) {
      const text = Array.from({ length: 14 }, () => pieces[next(pieces.length)]).join("");
      streamsAsWhole(text, 3 + next(9));
    }
  });

  it("are drawn once while the words after them stream", () => {
    const follow = vi.fn(() => null);
    const page = (more: string) => (
      <Markdown text={`See [the plan](https://a.example).\n\n${more}`} follow={follow} streaming />
    );
    const { rerender } = render(page("Next words\n\n"));
    follow.mockClear();
    for (const more of ["", "- a", "- a\n- b\n\nEnd", "- a\n- b\n\nEnd\n\nMore"]) {
      rerender(page(`Next words\n\n${more}`));
    }
    expect(follow).not.toHaveBeenCalled();
  });

  it("keep their place on the page to the end, a late definition and the finish included", () => {
    const text = "One.\n\n- a\n- b\n\n```\ncode\n```\n\nSee [the plan].\n\n| A |\n| - |\n| 1 |\n\n";
    const { container, rerender } = render(<Markdown text={text} streaming />);
    const before = [...(container.firstElementChild?.children ?? [])];
    expect(before).toHaveLength(5);
    const kept = () => [...(container.firstElementChild?.children ?? [])].slice(0, 5);
    for (const more of [
      "Next.\n\n",
      "Next.\n\nLast\n\n",
      "Next.\n\nLast\n\n[the plan]: https://a.example\n",
    ]) {
      rerender(<Markdown text={text + more} streaming />);
      kept().forEach((node, index) => expect(node).toBe(before[index]));
    }
    expect(screen.getByRole("link", { name: "the plan" })).toBeInTheDocument();
    rerender(<Markdown text={`${text}Next.\n\nLast\n\n[the plan]: https://a.example\n`} />);
    kept().forEach((node, index) => expect(node).toBe(before[index]));
  });

  it("start over when the words before them change", () => {
    const { container, rerender } = render(<Markdown text={"- a\n\nb\n\nc"} streaming />);
    for (const text of ["- a\n\n- b\n\nc", "x\n\n- a\n\n  b\n\nc", "x", ""]) {
      rerender(<Markdown text={text} streaming />);
      expectWhole(container, text);
    }
  });
});
