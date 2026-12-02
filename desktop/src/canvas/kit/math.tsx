// Display maths: an equation line, and fractions, powers, roots, sums and brackets to build it.
// A formula inside a sentence stays Unicode in `Text`.
import type { ReactNode } from "react";
import { placed } from "./place";

export function Equation(props: { label?: string; children?: ReactNode }): ReactNode {
  return (
    <div className="ac-equation" style={{ position: "relative" }} role="math" {...placed(props)}>
      <span>{props.children}</span>
      {props.label && <span className="ac-equation-label">{props.label}</span>}
    </div>
  );
}

export function Frac(props: { num: ReactNode; den: ReactNode }): ReactNode {
  return (
    <span className="ac-frac">
      <span>{props.num}</span>
      <span>{props.den}</span>
    </span>
  );
}

export function Paren(props: { open?: string; close?: string; children?: ReactNode }): ReactNode {
  return (
    <span style={{ display: "inline-flex", alignItems: "center" }}>
      <span style={{ fontSize: "1.6em", lineHeight: 1 }}>{props.open ?? "("}</span>
      {props.children}
      <span style={{ fontSize: "1.6em", lineHeight: 1 }}>{props.close ?? ")"}</span>
    </span>
  );
}

export function Pow(props: { base: ReactNode; exp: ReactNode }): ReactNode {
  return (
    <span>
      {props.base}
      <sup>{props.exp}</sup>
    </span>
  );
}

export function Sqrt(props: { children?: ReactNode }): ReactNode {
  return (
    <span>
      {"√"}
      <span className="ac-sqrt">{props.children}</span>
    </span>
  );
}

export function Sum(props: { from?: ReactNode; to?: ReactNode; sign?: string }): ReactNode {
  return (
    <span className="ac-sum">
      <small>{props.to}</small>
      <span className="ac-sum-sign">{props.sign ?? "∑"}</span>
      <small>{props.from}</small>
    </span>
  );
}
