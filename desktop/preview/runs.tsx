// A routine's run marks (Fable 2026-11-13), for Fable's look before the live session: a run that
// found something with money (Grow), one that found something without money, a run waiting on the
// user, and a quiet one, each drawn by the real RunMark beside a row's words, as a routine's sheet
// lists its runs. `bun run preview`, then /preview/runs.html. Demo data only.
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../src/renderer/app/main-window.css";
import { RunMark, type RunState } from "../src/renderer/app/routines/RunMark";

const ROWS: {
  state: RunState;
  book?: "grow" | "save";
  at: string;
  outcome: string;
  line: string;
}[] = [
  {
    state: "found",
    book: "grow",
    at: "Today 9:02 am",
    outcome: "Found 1",
    line: "Contoso's EU team wants the same plan: about $14,000 more a year.",
  },
  {
    state: "found",
    at: "Today 8:31 am",
    outcome: "Found 2",
    line: "Globex opened the pricing page twice; Wingtip is hiring 40 sales roles.",
  },
  {
    state: "waiting",
    at: "Today 8:00 am",
    outcome: "Waiting on you",
    line: "A follow-up to Priya Shah is drafted and waits for your yes.",
  },
  { state: "quiet", at: "Today 7:30 am", outcome: "Nothing new", line: "Read 6 new emails." },
];

function Runs() {
  return (
    <main className="min-h-dvh bg-paper p-10">
      <ul className="m-0 flex w-[460px] list-none flex-col divide-y divide-hair-2 rounded-[14px] bg-paper-2 p-0 shadow-(--shadow-sheet)">
        {ROWS.map((row) => (
          <li key={row.at} className="px-4 py-3">
            <div className="grid grid-cols-[14px_minmax(0,1fr)] items-start gap-x-3 text-left">
              <RunMark state={row.state} book={row.book} />
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-meta">
                  <b className="font-medium text-ink">{row.at}</b>
                  <span className="text-ink-3"> · {row.outcome}</span>
                </span>
                <span className="line-clamp-2 text-faint text-ink-2">{row.line}</span>
              </span>
            </div>
          </li>
        ))}
      </ul>
    </main>
  );
}

const root = document.getElementById("root");
if (root)
  createRoot(root).render(
    <StrictMode>
      <Runs />
    </StrictMode>,
  );
