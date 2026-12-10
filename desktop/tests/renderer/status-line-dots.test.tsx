// Atlas at work under its reply.
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StatusLine } from "../../src/renderer/app/session/StatusLine";

const dots = (status: HTMLElement) => status.querySelectorAll("[data-working-dots] i");

describe("Atlas at work", () => {
  it("shows the dots beside the orb while it has nothing to say", () => {
    render(<StatusLine line={null} note={null} />);
    const status = screen.getByRole("status", { name: "Atlas is working" });
    expect(dots(status)).toHaveLength(3);
  });

  it("shows what it is doing with the dots moving after the words, not a still ellipsis", () => {
    render(<StatusLine line="is checking your calendar" note={null} />);
    const status = screen.getByRole("status", { name: "Atlas is checking your calendar" });
    expect(status).toHaveTextContent(/^Checking your calendar$/);
    expect(dots(status)).toHaveLength(3);
  });

  it("formats lines without a leading 'is ' cleanly for assistive technology", () => {
    render(<StatusLine line="Checking Gmail…" note={null} />);
    const status = screen.getByRole("status", { name: "Atlas is checking Gmail" });
    expect(status).toHaveTextContent(/^Checking Gmail$/);
  });
});
