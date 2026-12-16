// Inline and display KaTeX math preprocessing and rendering, including currency protection and code
// block safety.
import { render } from "@testing-library/react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { describe, expect, it } from "vitest";
import { repairStreaming } from "../../src/renderer/components/markdown-repair";
import {
  MATH_REHYPE_PLUGINS,
  MATH_REMARK_PLUGINS,
  mathRehypePlugin,
  mathRemarkPlugin,
  prepareMathMarkdown,
} from "../../src/renderer/lib/markdown-math";

function renderMath(text: string) {
  return render(
    <ReactMarkdown
      remarkPlugins={[remarkGfm, mathRemarkPlugin]}
      rehypePlugins={[mathRehypePlugin]}
      skipHtml
    >
      {prepareMathMarkdown(text)}
    </ReactMarkdown>,
  );
}

describe("markdown math rendering with KaTeX", () => {
  it("renders inline dollar math expressions as KaTeX nodes", () => {
    const { container } = renderMath(
      "Churn $c = 1.4\\%$, horizon $t = 12$, identity $x^2 + y^2 = z^2$, and bound $O(n \\log n)$.",
    );

    expect(container.querySelectorAll(".katex")).toHaveLength(4);
    expect(container.querySelectorAll(".katex-display")).toHaveLength(0);
  });

  it("renders digit-starting inline math expressions as KaTeX", () => {
    const { container } = renderMath(
      "Growth $2^n$, sum $1 + 1 = 2$, compound $100(1 + g)^t$, and area $3.14 \\times r^2$.",
    );

    expect(container.querySelectorAll(".katex")).toHaveLength(4);
    expect(container.querySelectorAll(".katex-display")).toHaveLength(0);
  });

  it("renders single-line and multi-line $$ blocks as KaTeX display math", () => {
    const singleLine = renderMath("$$\\text{NRR}_{12} = (1 + e - c)^{12} \\approx 123.9\\%$$");
    expect(singleLine.container.querySelectorAll(".katex-display")).toHaveLength(1);
    expect(singleLine.container.querySelectorAll(".katex")).toHaveLength(1);

    const multiLine = renderMath(
      "$$\n\\text{NRR}_{12} = \\left(1 + e - c\\right)^{12} \\approx 123.9\\%\n$$",
    );
    expect(multiLine.container.querySelectorAll(".katex-display")).toHaveLength(1);
    expect(multiLine.container.querySelectorAll(".katex")).toHaveLength(1);

    const withPipes = renderMath("$$|x| + |y| = 1$$");
    expect(withPipes.container.querySelectorAll(".katex-display")).toHaveLength(1);
  });

  it("renders display math inside a blockquote without breaking the quote", () => {
    const { container } = renderMath("> $$\\text{NRR}_{12} = (1 + e - c)^{12}$$");

    expect(container.querySelector("blockquote")).not.toBeNull();
    expect(container.querySelectorAll("blockquote .katex-display")).toHaveLength(1);
  });

  it("converts LaTeX \\(...\\) and \\[...\\] delimiters into KaTeX", () => {
    const inline = renderMath("Use \\(c = 1.4\\%\\) and \\(x^2 + y^2 = z^2\\).");
    expect(inline.container.querySelectorAll(".katex")).toHaveLength(2);
    expect(inline.container.querySelectorAll(".katex-display")).toHaveLength(0);

    const displaySingle = renderMath("\\[E = mc^2\\]");
    expect(displaySingle.container.querySelectorAll(".katex-display")).toHaveLength(1);

    const displayMulti = renderMath("\\[\n\\sum_{i=1}^{n} i = \\frac{n(n+1)}{2}\n\\]");
    expect(displayMulti.container.querySelectorAll(".katex-display")).toHaveLength(1);

    const escaped = renderMath("Literal \\\\(not math\\\\) stays text.");
    expect(escaped.container.querySelectorAll(".katex")).toHaveLength(0);
  });

  it("keeps ordinary currency expressions literal with zero KaTeX nodes", () => {
    const cases = [
      "At a $250/mo ACV and $4,200 CAC",
      "Between $100 and $200",
      "Price went from $1.85M to $2.40M (+29.9%)",
      "Total is $50, $75, or $100.",
      "It costs $5 each",
      "Enterprise ARR hit **$1.85M** (+29.9% QoQ), up from **$1.42M**.",
      "Save $10-$20 per seat or $500k–$1.2M per year.",
      "Already escaped \\$100 and \\$200 stay literal.",
      "Use $HOME and $PATH in the shell.",
    ];

    for (const sample of cases) {
      const { container, unmount } = renderMath(sample);
      expect(container.querySelectorAll(".katex"), sample).toHaveLength(0);
      expect(container.textContent, sample).toContain("$");
      expect(container.textContent, sample).not.toContain("\\$");
      unmount();
    }
  });

  it("preserves currency amounts inside GFM tables", () => {
    const table = [
      "| Segment | Q3 ARR | Q4 ARR | Delta |",
      "| --- | ---: | ---: | ---: |",
      "| Enterprise | $1,420,500 | $1,845,200 | +$424.7k |",
      "| Total | **$2,542,900** | **$3,185,950** | **+$643.1k** |",
    ].join("\n");

    const { container } = renderMath(table);

    expect(container.querySelectorAll(".katex")).toHaveLength(0);
    expect(container.querySelectorAll("tbody tr")).toHaveLength(2);
    expect(container.textContent).toContain("$1,420,500");
    expect(container.textContent).toContain("$1,845,200");
    expect(container.textContent).toContain("+$424.7k");
  });

  it("keeps currency literal while rendering inline math in the same sentence", () => {
    const sentence =
      "At a $250/mo ACV and $4,200 CAC, payback is $\\frac{\\text{CAC}}{\\text{ACV} \\cdot g} = 21.0\\text{ mo}$.";
    const { container } = renderMath(sentence);

    expect(container.querySelectorAll(".katex")).toHaveLength(1);
    expect(container.textContent).toContain("$250/mo ACV and $4,200 CAC");
    expect(container.textContent).not.toContain("\\$");
  });

  it("handles currency adjacent to bold, parenthesized, and multi-block math", () => {
    const boldMix = renderMath("ARR hit **$1.85M**, with growth **$g = 29.9\\%$**.");
    expect(boldMix.container.querySelectorAll(".katex")).toHaveLength(1);
    expect(boldMix.container.textContent).toContain("$1.85M");

    const parenMix = renderMath("Costs $250/mo ($x = 12$ months).");
    expect(parenMix.container.querySelectorAll(".katex")).toHaveLength(1);
    expect(parenMix.container.textContent).toContain("$250/mo");

    const fullSpec = renderMath(
      [
        "With monthly churn $c = 1.4\\%$ and expansion $e = 3.2\\%$, your net retention compounds over $t = 12$ months as:",
        "",
        "$$\\text{NRR}_{12} = \\left(1 + e - c\\right)^{12} = (1.018)^{12} \\approx 123.9\\%$$",
        "",
        "At a $250/mo ACV and $4,200 CAC, payback is $\\frac{\\text{CAC}}{\\text{ACV} \\cdot g} = 21.0\\text{ mo}$.",
      ].join("\n"),
    );
    expect(fullSpec.container.querySelectorAll(".katex")).toHaveLength(5);
    expect(fullSpec.container.querySelectorAll(".katex-display")).toHaveLength(1);
    expect(fullSpec.container.textContent).toContain("$250/mo ACV and $4,200 CAC");
  });

  it("leaves fenced code blocks and inline code spans untouched", () => {
    const fencedBackticks =
      "```tex\n$foo$ and $$bar$$ and \\(a\\) and \\[b\\] and $100 to $200\n```";
    expect(prepareMathMarkdown(fencedBackticks)).toBe(fencedBackticks);
    const renderedBackticks = renderMath(fencedBackticks);
    expect(renderedBackticks.container.querySelectorAll(".katex")).toHaveLength(0);
    expect(renderedBackticks.container.querySelector("code")?.textContent).toContain("$foo$");
    expect(renderedBackticks.container.querySelector("code")?.textContent).toContain("$$bar$$");

    const fencedTildes = "~~~\n$foo$ and $$bar$$\n~~~";
    expect(prepareMathMarkdown(fencedTildes)).toBe(fencedTildes);
    expect(renderMath(fencedTildes).container.querySelectorAll(".katex")).toHaveLength(0);

    const inlineCode = "Keep `$foo$`, `$$bar$$`, `\\(a\\)`, `\\[b\\]`, and ``$baz$`` literal.";
    expect(prepareMathMarkdown(inlineCode)).toBe(inlineCode);
    const renderedInline = renderMath(inlineCode);
    expect(renderedInline.container.querySelectorAll(".katex")).toHaveLength(0);
    expect(renderedInline.container.textContent).toContain("$foo$");
    expect(renderedInline.container.textContent).toContain("$$bar$$");

    const currencyBeforeCode = renderMath("The fee is $50 and `$bar$` is a variable.");
    expect(currencyBeforeCode.container.querySelectorAll(".katex")).toHaveLength(0);
    expect(currencyBeforeCode.container.querySelector("code")?.textContent).toBe("$bar$");
    expect(currencyBeforeCode.container.textContent).toContain("$50");
  });

  it("renders math inside GFM table cells without breaking the table", () => {
    const table = [
      "| Metric | Formula |",
      "| --- | --- |",
      "| Energy | $$E = mc^2$$ |",
      "| Mass | \\[m = E/c^2\\] |",
    ].join("\n");

    const { container } = renderMath(table);

    expect(container.querySelectorAll("tbody tr")).toHaveLength(2);
    expect(container.querySelectorAll("tbody .katex")).toHaveLength(2);
  });

  it("exports plugin lists compatible with ReactMarkdown and survives malformed LaTeX", () => {
    const { container } = render(
      <ReactMarkdown
        remarkPlugins={[remarkGfm, ...MATH_REMARK_PLUGINS]}
        rehypePlugins={MATH_REHYPE_PLUGINS}
        skipHtml
      >
        {prepareMathMarkdown("Broken $\\frac{1}{$ and valid $x = 2$.")}
      </ReactMarkdown>,
    );

    expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(1);
    expect(container.textContent).toContain("valid");
  });

  it("renders unclosed streaming display math blocks cleanly after repairStreaming", () => {
    const multiLine = renderMath(
      repairStreaming("At $250/mo ACV:\n\n$$\n\\text{NRR}_{12} = (1 + e - c)^{12}"),
    );
    expect(multiLine.container.querySelectorAll(".katex-display")).toHaveLength(1);
    expect(multiLine.container.textContent).toContain("$250/mo");

    const singleLine = renderMath(repairStreaming("$$\\text{NRR}_{12} = (1 + e - c)^{12}"));
    expect(singleLine.container.querySelectorAll(".katex-display")).toHaveLength(1);
  });

  it("handles currency separated by a dash from inline math and escaped dollars inside \\(...\\)", () => {
    const dashed = renderMath("Costs $50\u2014$x = 12$.");
    expect(dashed.container.querySelectorAll(".katex")).toHaveLength(1);
    expect(dashed.container.textContent).toContain("$50");

    const dollarInParenMath = renderMath("Sum \\(\\$5 + \\$10 = \\$15\\).");
    expect(dollarInParenMath.container.querySelectorAll(".katex")).toHaveLength(1);
  });
});
