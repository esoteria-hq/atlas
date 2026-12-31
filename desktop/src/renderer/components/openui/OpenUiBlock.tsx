// Atlas-native inline generative UI renderer for ```openui fenced blocks in Markdown.
import { isElementNode, type ElementNode } from "@openuidev/lang-core";
import { type ReactNode, useState } from "react";
import { useTimer } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { Segmented } from "../ui/segmented";
import { type ChartSeries, OpenUiBarChart, OpenUiLineChart } from "./openui-charts";
import { parseOpenUi } from "./openui-library";

const COPY_FEEDBACK_MS = 1800;

function asString(value: unknown): string {
  if (typeof value === "string") return value;
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return "";
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.map(asString).filter((item) => item !== "");
}

function asElementArray(value: unknown): ElementNode[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is ElementNode => isElementNode(item));
}

function asChartSeries(value: unknown): ChartSeries[] {
  return asElementArray(value)
    .filter((node) => node.typeName === "Series")
    .map((node) => {
      const name = asString(node.props.name);
      const rawValues = Array.isArray(node.props.values) ? node.props.values : [];
      const values = rawValues
        .map((v) => (typeof v === "number" ? v : Number(v)))
        .filter((v) => Number.isFinite(v));
      return { name, values };
    })
    .filter((series) => series.values.length > 0);
}

function isNumericCell(value: unknown): boolean {
  if (typeof value === "number") return true;
  if (typeof value !== "string") return false;
  return /^[+-]?[$€£¥]?\d[\d,.]*(?:%|°[CF]?|(?:\s?(?:s|ms|min|hr|hrs|am|pm|km\/h|mph|mm|days?)))?$/i.test(
    value.trim(),
  );
}

function OpenUiTabs({ tabs }: { tabs: readonly ElementNode[] }) {
  const validTabs = tabs.filter((node) => node.typeName === "Tab");
  const [activeKey, setActiveKey] = useState("0");
  if (validTabs.length === 0) return null;

  const activeIndex = Math.min(Number(activeKey) || 0, validTabs.length - 1);
  const current = validTabs[activeIndex];
  const children = current ? asElementArray(current.props.children) : [];

  return (
    <div className="flex flex-col gap-3">
      <Segmented<string>
        label="Visual views"
        size="sm"
        value={String(activeIndex)}
        onChange={setActiveKey}
        options={validTabs.map((tab, idx) => ({
          value: String(idx),
          label: asString(tab.props.label) || `View ${idx + 1}`,
        }))}
      />
      <div className="flex flex-col gap-3">
        {children.map((child, idx) => (
          <OpenUiNode key={child.componentId ?? idx} node={child} />
        ))}
      </div>
    </div>
  );
}

function OpenUiChecklist({ items }: { items: readonly string[] }) {
  const [checked, setChecked] = useState<Record<number, boolean>>({});
  if (items.length === 0) return null;

  return (
    <div className="flex flex-col gap-1.5">
      {items.map((item, idx) => {
        const isDone = Boolean(checked[idx]);
        return (
          <button
            key={`${item}-${idx}`}
            type="button"
            role="checkbox"
            aria-checked={isDone}
            onClick={() => setChecked((prev) => ({ ...prev, [idx]: !prev[idx] }))}
            className="flex items-start gap-2.5 rounded-inset px-1 py-1 text-left text-meta text-ink transition-colors duration-150 hover:bg-paper"
          >
            <span
              aria-hidden="true"
              className={cn(
                "mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-[4px] border transition-colors duration-150",
                isDone
                  ? "border-ink bg-ink text-paper-2"
                  : "border-hair bg-paper-2 text-transparent",
              )}
            >
              <svg
                width="10"
                height="10"
                viewBox="0 0 12 12"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M2.5 6.2 5 8.7 9.5 3.5" />
              </svg>
            </span>
            <span className={cn(isDone && "text-ink-3 line-through")}>{item}</span>
          </button>
        );
      })}
    </div>
  );
}

function OpenUiNode({ node }: { node: ElementNode }): ReactNode {
  const { typeName } = node;
  const fields = node.props;

  switch (typeName) {
    case "Card": {
      const title = asString(fields.title);
      const subtitle = asString(fields.subtitle);
      const children = asElementArray(fields.children);
      return (
        <div className="flex flex-col gap-3">
          {(title || subtitle) && (
            <div>
              {title && <div className="text-row font-medium text-ink">{title}</div>}
              {subtitle && <div className="text-meta text-ink-3">{subtitle}</div>}
            </div>
          )}
          {children.map((child, idx) => (
            <OpenUiNode key={child.componentId ?? idx} node={child} />
          ))}
        </div>
      );
    }
    case "Header": {
      const title = asString(fields.title);
      const subtitle = asString(fields.subtitle);
      if (!title && !subtitle) return null;
      return (
        <div>
          {title && <div className="text-row font-medium text-ink">{title}</div>}
          {subtitle && <div className="text-meta text-ink-3">{subtitle}</div>}
        </div>
      );
    }
    case "Text": {
      const content = asString(fields.content);
      return content ? <p className="m-0 text-meta leading-relaxed text-ink-2">{content}</p> : null;
    }
    case "Badge": {
      const label = asString(fields.label);
      if (!label) return null;
      const solid = fields.emphasis === "solid";
      return (
        <span
          className={cn(
            "inline-flex w-fit items-center rounded-full px-2.5 py-0.5 text-faint font-medium",
            solid ? "bg-ink text-paper-2" : "bg-paper-3 text-ink-2",
          )}
        >
          {label}
        </span>
      );
    }
    case "Metric": {
      const label = asString(fields.label);
      const value = asString(fields.value);
      const delta = asString(fields.delta);
      if (!label && !value) return null;
      return (
        <div className="flex min-w-0 flex-col rounded-inset bg-paper px-3 py-2.5 shadow-(--shadow-line)">
          <div className="text-faint text-ink-3">{label}</div>
          <div className="mt-1 text-[22px] leading-tight font-bold text-ink tabular-nums">
            {value}
          </div>
          {delta && <div className="mt-0.5 text-faint text-ink-2">{delta}</div>}
        </div>
      );
    }
    case "Row": {
      const children = asElementArray(fields.children);
      if (children.length === 0) return null;
      const onlyBadges = children.every((child) => child.typeName === "Badge");
      if (onlyBadges) {
        return (
          <div className="flex flex-wrap items-center gap-1.5">
            {children.map((child, idx) => (
              <OpenUiNode key={child.componentId ?? idx} node={child} />
            ))}
          </div>
        );
      }
      return (
        <div
          className="grid gap-2.5"
          style={{
            gridTemplateColumns: `repeat(auto-fit, minmax(${children.length <= 2 ? 160 : 130}px, 1fr))`,
          }}
        >
          {children.map((child, idx) => (
            <OpenUiNode key={child.componentId ?? idx} node={child} />
          ))}
        </div>
      );
    }
    case "Stack": {
      const children = asElementArray(fields.children);
      return (
        <div className="flex flex-col gap-3">
          {children.map((child, idx) => (
            <OpenUiNode key={child.componentId ?? idx} node={child} />
          ))}
        </div>
      );
    }
    case "LineChart": {
      const labels = asStringArray(fields.labels);
      const series = asChartSeries(fields.series);
      const unit = asString(fields.unit) || undefined;
      const note = asString(fields.note) || undefined;
      return <OpenUiLineChart labels={labels} series={series} unit={unit} note={note} />;
    }
    case "BarChart": {
      const labels = asStringArray(fields.labels);
      const series = asChartSeries(fields.series);
      const unit = asString(fields.unit) || undefined;
      const note = asString(fields.note) || undefined;
      return <OpenUiBarChart labels={labels} series={series} unit={unit} note={note} />;
    }
    case "Table": {
      const columns = asStringArray(fields.columns);
      const rawRows = Array.isArray(fields.rows) ? fields.rows : [];
      const rows = rawRows
        .filter((row): row is unknown[] => Array.isArray(row))
        .map((row) => row.map((cell) => asString(cell)));
      if (columns.length === 0 && rows.length === 0) return null;
      const numericCols = columns.map(
        (_, colIdx) =>
          rows.length > 0 && rows.every((row) => !row[colIdx] || isNumericCell(row[colIdx])),
      );
      return (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-meta">
            {columns.length > 0 && (
              <thead>
                <tr>
                  {columns.map((col, idx) => (
                    <th
                      key={`${col}-${idx}`}
                      className={cn(
                        "border-b border-hair pr-3 pb-1.5 text-faint font-medium text-ink-3",
                        numericCols[idx] ? "text-right" : "text-left",
                      )}
                    >
                      {col}
                    </th>
                  ))}
                </tr>
              </thead>
            )}
            <tbody>
              {rows.map((row, rowIdx) => (
                <tr key={rowIdx} className="border-b border-hair-2 last:border-b-0">
                  {row.map((cell, colIdx) => (
                    <td
                      key={colIdx}
                      className={cn(
                        "py-1.5 pr-3 text-ink",
                        numericCols[colIdx] && "text-right tabular-nums",
                      )}
                    >
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    case "Timeline": {
      const items = asElementArray(fields.items).filter((item) => item.typeName === "TimelineItem");
      if (items.length === 0) return null;
      return (
        <div className="flex flex-col">
          {items.map((item, idx) => {
            const time = asString(item.props.time);
            const title = asString(item.props.title);
            const detail = asString(item.props.detail);
            const last = idx === items.length - 1;
            return (
              <div
                key={item.componentId ?? idx}
                className={cn("grid grid-cols-[68px_16px_1fr] gap-2", !last && "pb-3")}
              >
                <div className="pt-0.5 text-faint text-ink-3 tabular-nums">{time}</div>
                <div className="flex flex-col items-center">
                  <span
                    className={cn(
                      "mt-1 h-2 w-2 shrink-0 rounded-full",
                      idx === 0 ? "bg-ink" : "border border-ink-3 bg-paper-2",
                    )}
                  />
                  {!last && <span className="mt-1 w-px flex-1 bg-hair" />}
                </div>
                <div className="min-w-0">
                  <div className="text-meta font-medium text-ink">{title}</div>
                  {detail && <div className="text-faint text-ink-3">{detail}</div>}
                </div>
              </div>
            );
          })}
        </div>
      );
    }
    case "Callout": {
      const title = asString(fields.title);
      const text = asString(fields.text);
      if (!title && !text) return null;
      return (
        <div className="rounded-inset bg-paper px-3 py-2.5 text-meta leading-relaxed text-ink-2 shadow-(--shadow-line)">
          {title && <span className="font-medium text-ink">{title}: </span>}
          {text}
        </div>
      );
    }
    case "Checklist": {
      const items = asStringArray(fields.items);
      return <OpenUiChecklist items={items} />;
    }
    case "Tabs": {
      return <OpenUiTabs tabs={asElementArray(fields.tabs)} />;
    }
    default:
      return null;
  }
}

export function OpenUiBlock({ code, streaming = false }: { code: string; streaming?: boolean }) {
  const timer = useTimer();
  const [showCode, setShowCode] = useState(false);
  const [copied, setCopied] = useState(false);

  const parsed = parseOpenUi(code);

  const copySource = () => {
    if (!code || typeof navigator === "undefined" || !navigator.clipboard?.writeText) return;
    void navigator.clipboard.writeText(code).then(
      () => {
        setCopied(true);
        timer.start(COPY_FEEDBACK_MS, () => setCopied(false));
      },
      () => undefined,
    );
  };

  if (!parsed.root) {
    if (streaming) {
      return (
        <div
          className="my-2 rounded-[14px] bg-paper-2 px-4 py-3.5 text-meta text-ink-3 shadow-(--shadow-card)"
          data-openui-streaming="true"
        >
          Drawing visual...
        </div>
      );
    }
    return (
      <div className="markdown-code">
        <div className="markdown-code-bar select-none" data-copy-ignore="true">
          <span className="markdown-code-lang">openui</span>
          <button
            type="button"
            className="markdown-copy"
            data-copied={copied ? "true" : undefined}
            aria-label={copied ? "Copied OpenUI source" : "Copy OpenUI source"}
            onClick={copySource}
          >
            {copied ? "Copied" : "Copy"}
          </button>
        </div>
        <pre>
          <code className="language-openui">{code}</code>
        </pre>
      </div>
    );
  }

  return (
    <section
      className="my-2.5 flex flex-col gap-3 rounded-[14px] bg-paper-2 px-4 py-3.5 text-body shadow-(--shadow-card)"
      data-openui-block="true"
      aria-label="Inline visual"
    >
      {showCode ? (
        <pre className="m-0 overflow-x-auto rounded-inset bg-paper p-3 font-mono text-faint text-ink-2 shadow-(--shadow-line)">
          <code className="language-openui">{code}</code>
        </pre>
      ) : (
        <OpenUiNode node={parsed.root} />
      )}

      <div
        className="flex items-center justify-end gap-1.5 border-t border-hair-2 pt-2 select-none"
        data-copy-ignore="true"
      >
        <button
          type="button"
          className="markdown-copy"
          aria-pressed={showCode}
          onClick={() => setShowCode((prev) => !prev)}
        >
          {showCode ? "Visual" : "Code"}
        </button>
        <button
          type="button"
          className="markdown-copy"
          data-copied={copied ? "true" : undefined}
          aria-label={copied ? "Copied OpenUI source" : "Copy OpenUI source"}
          onClick={copySource}
        >
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
    </section>
  );
}
