import type {
  ActionLine,
  ApprovalEdits,
  CardBody,
  CalendarChange,
  CardFile,
} from "../../../desktop/src/contract/generated";

type Input = "text" | "long" | "time" | "addresses" | "count";
export type Line = {
  label: string;
  value: string;
  key?: string;
  input?: Input;
  before?: string | null;
};
type Review = {
  lines: Line[];
  files: CardFile[];
  warnings: string[];
};
type Value = string | string[] | number | undefined | null;

export function meetingTime(
  value: string,
  calendar: Pick<CalendarChange, "zone" | "all_day">,
  end = false,
) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return value;
  if (end && calendar.all_day) date.setUTCDate(date.getUTCDate() - 1);
  try {
    return new Intl.DateTimeFormat("en-US", {
      year: "numeric",
      month: "short",
      day: "numeric",
      ...(calendar.all_day
        ? { timeZone: "UTC" }
        : {
            timeZone: calendar.zone || undefined,
            hour: "numeric",
            minute: "2-digit",
            timeZoneName: "short",
          }),
    }).format(date);
  } catch {
    return value;
  }
}

export function review(body: CardBody): Review {
  const lines: Line[] = [];
  const warnings: string[] = [];
  let files: CardFile[] = [];
  function add(
    label: string,
    value: Value,
    key?: string,
    input: Input = "text",
    before?: string | null,
  ) {
    const text = Array.isArray(value) ? value.join(", ") : String(value ?? "");
    if (text || key || before)
      lines.push({ label, value: text, key, input, before });
  }
  function changes(items: ActionLine[]) {
    for (const item of items)
      add(item.label, item.value, undefined, "text", item.before);
  }
  switch (body.kind) {
    case "email.send": {
      const e = body.email;
      if (e.replying_to)
        add("Replying to " + e.replying_to.sender, e.replying_to.preview);
      add("To", e.to, "to", "addresses");
      add("Cc", e.cc, "cc", "addresses");
      add("Bcc", e.bcc, "bcc", "addresses");
      add("Subject", e.subject, e.thread_id ? undefined : "subject");
      add("Message", e.body, "body", "long", body.email_before?.body);
      add("Signature", e.signature);
      add("Footer", e.footer);
      files = e.attached ?? [];
      break;
    }
    case "calendar.change": {
      const c = body.calendar;
      const editable = c.action === "create" || c.action === "update";
      const field = (name: string) => (editable ? name : undefined);
      add("Meeting", c.title, field("title"), "text", c.before?.title);
      add(
        c.all_day ? "First day" : "Starts",
        c.start,
        field("start"),
        "time",
        c.before?.start,
      );
      add(
        c.all_day ? "Last day" : "Ends",
        c.end,
        field("end"),
        "time",
        c.before?.end,
      );
      add("Time zone", c.zone);
      add(
        "Location",
        c.location,
        field("location"),
        "text",
        c.before?.location,
      );
      add("Invited", c.attendees, field("attendees"), "addresses");
      add("Removed", c.removed);
      add("Response", c.response);
      add(
        c.notes_cut ? "Notes (partial)" : "Notes",
        c.description,
        c.notes_cut ? undefined : field("description"),
        "long",
      );
      if (c.conference) add("Video call", "Adds a meeting link");
      if (c.declines)
        warnings.push("Only the organizer will be notified that you declined.");
      break;
    }
    case "slack.send": {
      const s = body.slack;
      add("Workspace", s.workspace);
      add("To", s.destination.label);
      if (s.destination.shared)
        warnings.push("Shared with other organizations.");
      add("Members", s.destination.members);
      if (s.thread) add("Replying to " + s.thread.author, s.thread.preview);
      add("Message", s.text, "text", "long");
      warnings.push(...s.warnings);
      files = s.attached ?? [];
      break;
    }
    case "imessage.send": {
      const t = body.text_message;
      add("From", t.mac);
      add("To", t.to);
      add("People", t.people);
      if (t.replying_to)
        add("Replying to " + t.replying_to.sender, t.replying_to.text);
      add("Message", t.text, "text", "long");
      files = t.attached ?? [];
      break;
    }
    case "notes.append": {
      const n = body.note;
      add("On", n.mac);
      add("Note", [n.account, n.folder, n.title].filter(Boolean).join(" / "));
      if (n.shared !== false)
        warnings.push(
          n.shared
            ? "This note is shared."
            : "Atlas couldn’t check who can read this note.",
        );
      add("Add to note", n.text, "text", "long");
      break;
    }
    case "crm.change": {
      const c = body.crm;
      add(c.crm, c.name);
      add("Record", c.record);
      for (const item of c.changes)
        add(item.label, item.new, item.field, "text", item.old);
      if (c.note !== null) add("Note", c.note, "note", "long");
      break;
    }
    case "google.request":
    case "microsoft.request":
    case "tool.request": {
      const r = body.request;
      add("App", r.app);
      add("Operation", r.method_id);
      add("Request", r.http_method + " " + r.url);
      add("Body", r.body);
      if (body.kind === "tool.request")
        add("Result", body.action_said || body.action_result);
      break;
    }
    case "tool.action":
      add("App", body.tool_action.app);
      changes(body.tool_action.lines);
      add("Result", body.action_said || body.action_result);
      break;
    case "browser.send":
      add(body.browser.title || body.browser.site, body.browser.url);
      for (const f of body.browser.fields)
        add(f.label, f.value, f.label, f.one_line ? "text" : "long");
      add("Button", body.browser.button);
      break;
    case "auto_review.action": {
      const a = body.auto_review;
      add("App", a.app);
      add("Reason", a.reason);
      add("Review unavailable", a.why_failed);
      changes(a.lines);
      add("Always allow would save", a.rule);
      break;
    }
    case "screen_control.lease":
      add("Computer", body.screen_control.device_name);
      add(
        "To stop",
        "Move the mouse, use Stop or press " +
          body.screen_control.shortcut +
          " on the computer.",
      );
      break;
    case "mac_app.use":
      add("On your Mac", body.mac_app.app);
      add(
        "Access",
        "Allow for this request. Always allow gives Atlas access on future requests.",
      );
      break;
    case "rule.change":
      add("Action", body.rule.action);
      add(
        body.rule.kind.replaceAll("_", " "),
        body.rule.text,
        undefined,
        "text",
        body.rule.before?.text,
      );
      break;
    case "skill.save":
      add("Skill", body.skill.name);
      add("Description", body.skill.description);
      add("Why", body.skill.why);
      add("Instructions", body.skill.body);
      break;
    case "lessons.offer":
      add("Why", body.offer.said);
      add(body.offer.changes.replaceAll("_", " "), body.offer.change);
      break;
    case "credits.spend": {
      const s = body.spend;
      add(s.app, s.action);
      add("List", s.prospect_list);
      add("Count", s.count, "count", "count");
      add("Credits each", s.credits_each);
      add("Estimated credits", s.estimated_credits);
      add("Balance", s.balance);
      if (s.left_out) add("Left out", s.left_out);
      warnings.push(...s.warnings);
      add("Result", s.outcome?.said);
      add("Credits spent", s.outcome?.credits_spent);
      break;
    }
    case "credits.app_action":
    case "app.launch": {
      const a = body.kind === "app.launch" ? body.app_launch : body.app_action;
      add(a.app, a.action);
      if ("campaign" in a) {
        add("Campaign", a.campaign);
        add("People", a.people);
        add("Operation", a.called);
      } else {
        add(
          a.up_to ? "Maximum credits" : "Estimated credits",
          a.estimated_credits,
        );
        add("Balance", a.balance);
        warnings.push(...a.warnings);
        add("Credits spent", a.outcome?.credits_spent);
      }
      for (const arg of a.runs_on) add(arg.name, arg.value);
      add("Result", a.outcome?.said);
      add("Answer", a.outcome?.answer);
      break;
    }
    case "instantly.send": {
      const c = body.campaign;
      add(c.workspace, c.campaign);
      add("Status", c.status);
      add("People", c.people);
      add("From", c.sending_accounts);
      add("Adding", c.adding);
      add("Left out", c.left_out);
      add("Cc", c.cc);
      add("Bcc", c.bcc);
      add("Schedule", c.schedule);
      add("Daily limit", c.daily_limit);
      add("Stop on reply", c.stop_on_reply ? "Yes" : "No");
      c.emails.forEach((email, i) => {
        for (const v of email.variants)
          add("Email " + (i + 1) + " · " + v.subject, v.text);
        if (email.then_wait_days) add("Wait (days)", email.then_wait_days);
      });
      add("Result", c.outcome);
      break;
    }
    case "finance.write": {
      const f = body.finance;
      add(f.app, f.action);
      add("Amount", f.money?.display);
      changes(f.lines);
      warnings.push(...f.warnings);
      add("Result", f.outcome);
      break;
    }
    case "finance.buy": {
      const p = body.purchase;
      if (p.test) warnings.push("Test purchase");
      add(p.merchant, p.item);
      add("Site", p.site);
      add("Total", p.amount.display);
      add("Payment method", p.receipt?.paid_with || p.card);
      changes(p.lines);
      add("Status", p.status);
      add("Result", p.outcome);
      add("Confirmation", p.confirmation);
      add("Order", p.receipt?.order);
      break;
    }
    default:
      return unsupported(body);
  }
  return { lines, files, warnings };
}

function unsupported(_: never): Review {
  return {
    lines: [],
    files: [],
    warnings: ["Open this action in Atlas on your computer to review it."],
  };
}

export function editsFor(
  body: CardBody,
  values: Record<string, string>,
  removed: number[] = [],
): ApprovalEdits | undefined {
  const { lines, files } = review(body);
  const fields = lines.flatMap<[string, string]>(({ key, value }) => {
    if (!key || !Object.hasOwn(values, key) || values[key] === value) return [];
    return [[key, values[key]]];
  });
  if (body.kind === "browser.send")
    return fields.length ? { fields: Object.fromEntries(fields) } : undefined;
  const edits: Record<string, string | string[] | number | number[]> =
    Object.fromEntries(fields);
  for (const { key, input } of lines) {
    if (!key || !Object.hasOwn(edits, key)) continue;
    if (input === "addresses")
      edits[key] = values[key]
        .split(/[,;\n]/)
        .map((s) => s.trim())
        .filter(Boolean);
    if (input === "count") edits[key] = Number(values[key]);
  }
  if (files.length && removed.length)
    edits.files = files.map((_, i) => i).filter((i) => !removed.includes(i));
  return Object.keys(edits).length ? edits : undefined;
}
