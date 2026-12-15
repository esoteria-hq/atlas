import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { CopyKey } from "../../src/renderer/components/copy-key";
import { Markdown } from "../../src/renderer/components/markdown";

const SAMPLE_REPLY = [
  "### Q4 Engineering & Finance Review",
  "",
  "- **Enterprise ARR** hit **$1.85M** (+29.9% QoQ)",
  "- Top blocker: [SOC2 Type II Audit](https://example.com/soc2)",
  "",
  "```ts",
  "export async function settleApproval(id: string): Promise<boolean> {",
  "  return id.length > 0;",
  "}",
  "```",
  "",
  "| Segment | Q3 ARR | Q4 ARR | NRR |",
  "| --- | --- | --- | --- |",
  "| Enterprise | $1,420,500 | $1,845,200 | 129.9% |",
  "| Mid-Market | $812,000 | $948,600 | 116.8% |",
  "",
  "With churn $c = 1.4\\%$ and expansion $e = 3.2\\%$, net retention compounds as:",
  "",
  "$$\\text{NRR}_{12} = (1 + e - c)^{12} \\approx 123.9\\%$$",
  "",
  "At $250/mo ACV and $4,200 CAC, payback is $\\frac{\\text{CAC}}{\\text{ACV} \\cdot g} = 21.0\\text{ mo}$.",
].join("\n");

describe("Markdown rich rendering integration", () => {
  it("renders syntax-highlighted code, supercharged table, KaTeX math, and literal currency together", async () => {
    const user = userEvent.setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    const { container } = render(<Markdown text={SAMPLE_REPLY} />);

    expect(container.querySelector(".markdown-code-lang")?.textContent).toBe("typescript");
    await waitFor(() => {
      const colouredSpans = container.querySelectorAll(".markdown-code pre code span[style]");
      expect(colouredSpans.length).toBeGreaterThan(0);
    });

    const numericCells = container.querySelectorAll('.markdown-table-el td[data-align="right"]');
    expect(numericCells.length).toBe(6);

    await user.click(screen.getByRole("button", { name: "Copy table for Slack" }));
    expect(writeText).toHaveBeenCalledWith(expect.stringContaining("```"));
    expect(writeText).toHaveBeenCalledWith(expect.stringContaining("$1,845,200"));

    await user.click(screen.getByRole("button", { name: "Expand table" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();

    expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(4);
    expect(container.querySelectorAll(".katex-display").length).toBe(1);
    expect(container.textContent).toContain("$250/mo ACV and $4,200 CAC");
    expect(container.textContent).toContain("$1.85M");
  });

  it("copies rich HTML and plain Markdown via CopyKey", async () => {
    const user = userEvent.setup();
    const written: unknown[] = [];
    const write = vi.fn().mockImplementation((items: unknown[]) => {
      written.push(...items);
      return Promise.resolve();
    });
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { write, writeText },
      configurable: true,
    });

    render(<CopyKey text={SAMPLE_REPLY} rich />);
    await user.click(screen.getByRole("button", { name: "Copy" }));

    expect(write.mock.calls.length + writeText.mock.calls.length).toBeGreaterThan(0);
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  });
});
