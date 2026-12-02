// Layout and headline figures: a grid, a row of metrics, and a segmented switch between views.
import type { ReactNode } from "react";
import { placed } from "./place";
import type { Tone } from "./text";

export type GridColumns = 2 | 3 | 4 | 5 | 6 | 7;

export function Grid(props: {
  columns?: GridColumns;
  /** Cells share hairlines in one frame. */
  joined?: boolean;
  plain?: boolean;
  children?: ReactNode;
}): ReactNode {
  return (
    <div
      className="ac-grid"
      data-joined={props.joined === true}
      data-plain={props.plain === true}
      style={{ gridTemplateColumns: `repeat(${props.columns ?? 2}, minmax(0, 1fr))` }}
      {...placed(props)}
    >
      {props.children}
    </div>
  );
}

export interface Metric {
  value: string;
  label: string;
  detail?: string;
  tone?: Tone;
}

export function Metrics(props: { metrics: Metric[] }): ReactNode {
  return (
    <div className="ac-metrics" {...placed(props)}>
      {props.metrics.map((metric, index) => (
        <div key={index}>
          <div className={`ac-metric-value${metric.tone ? ` ac-tone-${metric.tone}` : ""}`}>
            {metric.value}
          </div>
          <div className="ac-metric-label">{metric.label}</div>
          {metric.detail && <div className="ac-meta">{metric.detail}</div>}
        </div>
      ))}
    </div>
  );
}

export interface SegmentedOption<T extends string = string> {
  value: T;
  label: string;
  count?: number;
}

/** Switches what the reader sees; nothing they pick is saved. */
export function Segmented<T extends string = string>(props: {
  options: (T | SegmentedOption<T>)[];
  value: T;
  onChange: (value: T) => void;
}): ReactNode {
  return (
    <div className="ac-segmented" role="group" {...placed(props)}>
      {props.options.map((option) => {
        const { value, label, count } =
          typeof option === "string" ? { value: option, label: option, count: undefined } : option;
        return (
          <button
            key={value}
            aria-pressed={value === props.value}
            onClick={() => props.onChange(value)}
          >
            {label}
            {count !== undefined && <span className="ac-count">{count}</span>}
          </button>
        );
      })}
    </div>
  );
}
