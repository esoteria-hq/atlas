import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { describe, expect, it, vi } from "vitest";
import { MarkdownTable } from "../../src/renderer/components/markdown-table";
import {
  detectColumnAlignments,
  extractTableModel,
  formatTableAsMarkdown,
  formatTableForSlack,
  isNumericCell,
  type TableAlign,
  type TableModel,
} from "../../src/renderer/lib/markdown-table";

const WORKTREE_SAMPLE_MODEL: TableModel = {
  headers: ["Segment", "Q3 ARR", "Q4 ARR", "NRR", "Delta"],
  rows: [
    ["Enterprise", "$1,420,500", "$1,845,200", "129.9%", "+$424.7k"],
    ["Mid-Market", "$812,000", "$948,600", "116.8%", "+$136.6k"],
    ["Self-Serve", "$310,400", "$392,150", "108.4%", "+$81.8k"],
    ["Total", "$2,542,900", "$3,185,950", "122.4%", "+$643.1k"],
  ],
  alignments: ["left", "right", "right", "right", "right"],
};

function stubClipboard() {
  const writeText = vi.fn(() => Promise.resolve());
  Object.defineProperty(navigator, "clipboard", {
    value: { writeText },
    configurable: true,
  });
  return writeText;
}

describe("isNumericCell", () => {
  it.each([
    "0",
    "42",
    "-7",
    "+12",
    "3.14",
    ".5",
    "-0.25",
    "1,420,500",
    "1,234.56",
    "$1,420,500",
    "-$50.00",
    "+$424.7k",
    "$-500",
    "€99.95",
    "£1.2M",
    "¥50,000",
    "129.9%",
    "-12.5%",
    "−12.5%",
    "($1,200)",
    "($424.7k)",
    "(12.5%)",
    "(1,500)",
    "3.2x",
    "2.5B",
    "1.5T",
    "  $100.00  ",
  ])("recognizes %j as numeric", (value) => {
    expect(isNumericCell(value)).toBe(true);
  });

  it.each([
    "",
    "   ",
    "—",
    "–",
    "-",
    "N/A",
    "n/a",
    "Enterprise",
    "Q3 ARR",
    "2026-01-15",
    "v2.1.0",
    "123-456-7890",
    "100 users signed up",
    "14.5 mo",
    "$",
    "%",
    "()",
    "12,34",
    "(-$100)",
    "$100 - $200",
  ])("rejects non-numeric value %j", (value) => {
    expect(isNumericCell(value)).toBe(false);
  });
});

describe("detectColumnAlignments", () => {
  it("auto-right-aligns columns where at least 70% of non-placeholder cells are numeric", () => {
    const rows = [
      ["Enterprise", "$1,420,500", "129.9%", "Active"],
      ["Mid-Market", "$812,000", "—", "Active"],
      ["Self-Serve", "$310,400", "N/A", "2"],
      ["Other", "n/a", "108.4%", "Paused"],
    ];
    expect(detectColumnAlignments(rows)).toEqual(["left", "right", "right", "left"]);
  });

  it("requires at least 70% numeric ratio and at least one numeric cell", () => {
    const rows = [
      ["100", "100", "—"],
      ["200", "200", "N/A"],
      ["300", "three", ""],
      ["400", "four", "-"],
      ["five", "five", "n/a"],
    ];
    // col 0: 4/5 = 80% -> right; col 1: 2/5 = 40% -> left; col 2: 0 numeric -> left
    expect(detectColumnAlignments(rows)).toEqual(["right", "left", "left"]);
  });

  it("respects explicit center and right alignments over auto-detection", () => {
    const rows = [
      ["US", "Enterprise", "42"],
      ["UK", "Mid-Market", "99"],
    ];
    const explicit: (TableAlign | null)[] = ["center", "right", "center"];
    expect(detectColumnAlignments(rows, explicit)).toEqual(["center", "right", "center"]);
  });

  it("still auto-right-aligns numeric columns when explicit alignment is null or left", () => {
    const rows = [
      ["Enterprise", "$1,000"],
      ["Mid-Market", "$2,000"],
    ];
    expect(detectColumnAlignments(rows, ["left", "left"])).toEqual(["left", "right"]);
  });
});

describe("formatTableForSlack", () => {
  it("formats a fenced monospace table with padded alignment and header separator", () => {
    const formatted = formatTableForSlack(WORKTREE_SAMPLE_MODEL);
    expect(formatted).toBe(
      [
        "```",
        "Segment    |     Q3 ARR |     Q4 ARR |    NRR |    Delta",
        "-----------+------------+------------+--------+---------",
        "Enterprise | $1,420,500 | $1,845,200 | 129.9% | +$424.7k",
        "Mid-Market |   $812,000 |   $948,600 | 116.8% | +$136.6k",
        "Self-Serve |   $310,400 |   $392,150 | 108.4% |  +$81.8k",
        "Total      | $2,542,900 | $3,185,950 | 122.4% | +$643.1k",
        "```",
      ].join("\n"),
    );
  });

  it("centers center-aligned columns and normalizes internal whitespace", () => {
    const model: TableModel = {
      headers: ["Code", "Amount"],
      rows: [["US", "  $12\n\t "]],
      alignments: ["center", "right"],
    };
    expect(formatTableForSlack(model)).toBe(
      ["```", "Code | Amount", "-----+-------", " US  |    $12", "```"].join("\n"),
    );
  });
});

describe("formatTableAsMarkdown", () => {
  it("formats a GFM pipe table with alignment markers and escaped backslashes and pipes", () => {
    const model: TableModel = {
      headers: ["Metric", "Region", "Value | Note"],
      rows: [
        ["ARR", "US", "$1,200 | est"],
        ["NRR", "EU", "120%"],
        ["Path", "Win", "C:\\data\\|raw"],
      ],
      alignments: ["left", "center", "right"],
    };
    expect(formatTableAsMarkdown(model)).toBe(
      [
        "| Metric | Region | Value \\| Note |",
        "| :--- | :---: | ---: |",
        "| ARR | US | $1,200 \\| est |",
        "| NRR | EU | 120% |",
        "| Path | Win | C:\\\\data\\\\\\|raw |",
      ].join("\n"),
    );
  });
});

describe("extractTableModel", () => {
  it("extracts headers, rows, explicit alignments, and auto-detected numeric columns from DOM", () => {
    const container = document.createElement("div");
    container.innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Segment</th>
            <th style="text-align: center">Tier</th>
            <th>ARR</th>
          </tr>
        </thead>
        <tbody>
          <tr><td>Enterprise</td><td>A</td><td>$1,420,500</td></tr>
          <tr><td>Mid-Market</td><td>B</td><td>$812,000</td></tr>
        </tbody>
      </table>
    `;
    const table = container.querySelector("table");
    expect(table).not.toBeNull();
    if (!table) return;
    expect(extractTableModel(table)).toEqual({
      headers: ["Segment", "Tier", "ARR"],
      rows: [
        ["Enterprise", "A", "$1,420,500"],
        ["Mid-Market", "B", "$812,000"],
      ],
      alignments: ["left", "center", "right"],
    });
  });
});

describe("<MarkdownTable>", () => {
  const SAMPLE_MARKDOWN = [
    "| Segment | Region | Q3 ARR | NRR |",
    "| --- | :---: | --- | --- |",
    "| Enterprise | US | $1,420,500 | 129.9% |",
    "| **Total** | **All** | **$1,420,500** | **129.9%** |",
  ].join("\n");

  function renderMarkdownTable(markdown = SAMPLE_MARKDOWN) {
    return render(
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{ table: ({ children }) => <MarkdownTable>{children}</MarkdownTable> }}
      >
        {markdown}
      </ReactMarkdown>,
    );
  }

  it("renders metadata and auto-right-aligns numeric columns while preserving center alignment", () => {
    const { container } = renderMarkdownTable();

    expect(container.querySelector(".markdown-table-card")).not.toBeNull();
    expect(screen.getByText("2 rows · 4 columns")).toBeVisible();

    const headers = screen.getAllByRole("columnheader");
    expect(headers[0]).toHaveAttribute("data-align", "left");
    expect(headers[0]).not.toHaveClass("markdown-num");
    expect(headers[1]).toHaveAttribute("data-align", "center");
    expect(headers[2]).toHaveAttribute("data-align", "right");
    expect(headers[2]).toHaveClass("markdown-num");
    expect(headers[3]).toHaveAttribute("data-align", "right");
    expect(headers[3]).toHaveClass("markdown-num");

    const cells = screen.getAllByRole("cell");
    // Row 2 has bolded currency & percentage inside <strong>
    expect(cells[4]).toHaveAttribute("data-align", "left");
    expect(cells[5]).toHaveAttribute("data-align", "center");
    expect(cells[6]).toHaveAttribute("data-align", "right");
    expect(cells[6]).toHaveClass("markdown-num");
    expect(cells[7]).toHaveAttribute("data-align", "right");
    expect(cells[7]).toHaveClass("markdown-num");
  });

  it("uses singular row/column labels for 1x1 tables", () => {
    renderMarkdownTable("| Metric |\n| --- |\n| 42 |");
    expect(screen.getByText("1 row · 1 column")).toBeVisible();
  });

  it("copies formatted Slack table to clipboard and resets Copied label after 1800ms", async () => {
    vi.useFakeTimers();
    const writeText = stubClipboard();
    renderMarkdownTable();

    const slackButton = screen.getByRole("button", { name: "Copy table for Slack" });
    await act(async () => {
      fireEvent.click(slackButton);
      await Promise.resolve();
    });

    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText).toHaveBeenCalledWith(
      [
        "```",
        "Segment    | Region |     Q3 ARR |    NRR",
        "-----------+--------+------------+-------",
        "Enterprise |   US   | $1,420,500 | 129.9%",
        "Total      |  All   | $1,420,500 | 129.9%",
        "```",
      ].join("\n"),
    );
    expect(slackButton).toHaveTextContent("Copied");
    expect(slackButton).toHaveAttribute("data-copied", "true");

    act(() => {
      vi.advanceTimersByTime(1800);
    });
    expect(slackButton).toHaveTextContent("Copy for Slack");
    expect(slackButton).not.toHaveAttribute("data-copied");
  });

  it("copies GFM Markdown to clipboard and resets Copied label after 1800ms", async () => {
    vi.useFakeTimers();
    const writeText = stubClipboard();
    renderMarkdownTable();

    const mdButton = screen.getByRole("button", { name: "Copy table as Markdown" });
    await act(async () => {
      fireEvent.click(mdButton);
      await Promise.resolve();
    });

    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText).toHaveBeenCalledWith(
      [
        "| Segment | Region | Q3 ARR | NRR |",
        "| :--- | :---: | ---: | ---: |",
        "| Enterprise | US | $1,420,500 | 129.9% |",
        "| Total | All | $1,420,500 | 129.9% |",
      ].join("\n"),
    );
    expect(mdButton).toHaveTextContent("Copied");

    act(() => {
      vi.advanceTimersByTime(1800);
    });
    expect(mdButton).toHaveTextContent("Markdown");
  });

  it("opens an expanded modal dialog with the table and closes via Close button", async () => {
    const user = userEvent.setup();
    const writeText = stubClipboard();
    renderMarkdownTable();

    expect(screen.queryByRole("dialog")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Expand table" }));

    const dialog = screen.getByRole("dialog");
    expect(dialog).toBeVisible();
    expect(within(dialog).getByText("Enterprise")).toBeVisible();
    expect(within(dialog).getByRole("columnheader", { name: "Q3 ARR" })).toHaveClass(
      "markdown-num",
    );

    await user.click(within(dialog).getByRole("button", { name: "Copy table for Slack" }));
    expect(writeText).toHaveBeenCalledTimes(1);

    await user.click(within(dialog).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
