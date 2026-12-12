import { useEffect, useState } from "react";
import { Bead } from "./capsule";
import { Review } from "./day";
import { Orb } from "./orb";
import {
  section,
  actions,
  btn,
  detail,
  go,
  intro,
  label,
  list,
  row,
  search,
  tabs,
  tile,
} from "./parts";

export function Undo({
  back = "review",
  receipt = "receipt",
}: {
  back?: string;
  receipt?: string;
}) {
  const [seconds, setSeconds] = useState(5);
  useEffect(() => {
    const params = new URLSearchParams(location.search);
    if (params.has("board") || params.has("gallery")) return;
    if (!seconds) {
      go(receipt);
      return;
    }
    const timer = setTimeout(() => setSeconds(seconds - 1), 1000);
    return () => clearTimeout(timer);
  }, [seconds, receipt]);
  return (
    <div className="capsule countdown">
      <Bead />
      <div className="grow">
        <b role="status">Sending in {seconds}s</b>
        <progress aria-label="Time to undo" max={5} value={seconds} />
      </div>
      {btn("Undo", back, false, "undo")}
    </div>
  );
}

section("Resume work");
detail("undo", "Sending", "review", <Review pending />, <Undo />);
detail(
  "running",
  "Task in progress",
  "chat",
  <>
    <div className="hero">
      <Orb size={74} state="working" />
      <h2>Q4 territory research</h2>
      <p>Looking for recent replies</p>
    </div>
    {label("Steps · 3 of 4")}
    <progress aria-label="Steps" max={4} value={3} />
    {list(
      row("check", "Read the sales plan", "34 accounts"),
      row("check", "Match contacts to deals", "6 open deals"),
      row("reload", "Find recent conversations", "Reading Gmail and Slack"),
      row("clock", "Rank accounts by next step"),
    )}
    {label("Working file")}
    {row(tile("grid"), "Q4 sales plan", "Spreadsheet · 34 rows", "documents")}
  </>,
  actions(btn("Stop"), btn("View result", "result", true)),
);
detail(
  "browse",
  "Connectors",
  "connectors",
  <>
    {search("Search apps")}
    {tabs(["Browse apps"], ["Connected 3", "connectors"])}
    {intro("Browse apps")}
    {list(
      row("work", "Productivity", "Slack, Notion and Linear"),
      row("sales", "Sales", "HubSpot and Salesforce"),
      row("marketing", "Marketing", "Mailchimp and more"),
      row("eng", "Engineering", "GitHub and more"),
    )}
    {label("Custom")}
    {row("plus", "Add custom MCP")}
  </>,
);
