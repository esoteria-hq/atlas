// The Secure Form (GLOSSARY: Secure Form): Atlas asks the user to type a password, code, card
// detail or other private value, and what they type goes straight into a field on the cloud
// computer's page; Atlas never sees it. In a chat it is an asked card under the reply whose
// RequestUserForm step asked (`AskedCards.tsx`); a background run's form is on Approvals (`WorkAsks`). A form with
// a secret field is a row (the site's tile, its title, "Opens a secure form", Open) whose Open shows
// the form in a panel with Cancel and Submit; one with no secret field is a card with its fields
// and Submit inline. Cancel is the user's no (`secure_form.dismiss`): the form ends, reads
// Cancelled, and Atlas carries on knowing they declined; Escape or a click outside only closes the
// panel, and the form still waits (docs/adr/2026-12-01-cancel-on-a-secure-form-ends-it.md). Neither
// offers the Screen. Outside a chat it has Not
// now, which sets its work aside until the morning, as every card there does, and Stop, which calls
// its work off (`task.stop` on the form's task) while the form waits and while its fill runs.
// Unlike a Dismiss, a Stop holds off no
// new card: the next run may ask again (`store.login_cards`).
// The values live only in the form's own state while typed: Submit sends them on their own
// request (`secure_form.submit`), never in the chat's messages, and the inputs are emptied once
// sent; closing the panel, by Cancel or not, drops them. A login the Vault can keep (`savable`) offers
// "Save to the Vault", ticked already, sent with Submit as `saving`; the page's password rules show
// word for word. An uncertain fill says the page may already hold what was typed, or have
// submitted its code, and offers Cancel only. In a chat a form that ended (filled, cancelled, no
// longer needed) shrinks to its settled line.
import { answerOf } from "../../api";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type {
  SecureForm,
  SecureFormField,
  SecureFormSaving,
  SecureFormState,
} from "../../../contract/generated";
import { useKeepAskedCard } from "../../api/asked-cards";
import { useEngine } from "../../api/engine-context";
import { EXECUTIONS } from "../../api/executions";
import {
  aboutWords,
  CardFoot,
  CardFrame,
  type CardFrom,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
  type SettledLine,
} from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { ConnectorMark } from "../connectors/connector-parts";
import type { WorkNotNow } from "./use-card-attention";
import { NotNowKey } from "../../components/not-now-key";
import { useCardRequest } from "./use-card-request";

/** What an inline form says of where the values go; a form for a code alone says nothing. */
export const STRAIGHT_IN =
  "What you type goes straight into the page on your cloud computer. Atlas never sees it.";

const ROW =
  "flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[10px] bg-paper-2 px-3 py-2.5 shadow-sheet";

/** What a filled login form says of the user's choice. */
const SAVED: Record<SecureFormSaving, string> = {
  vault: "Saved to your Vault.",
  once: "Used once, not saved.",
};

/** What a form says in place of its fields once it no longer waits. */
function settledWords(form: SecureForm): string {
  switch (form.state) {
    case "waiting":
      return "";
    case "uncertain":
      return form.submit_after_fill
        ? "The fill outcome is unknown. The code may already have been submitted."
        : "The fill outcome is unknown. The page may already hold what you typed.";
    case "filled": {
      const missed = (form.receipt ?? []).filter((each) => each.status !== "filled").length;
      const filled = missed ? `Filled in, ${missed} not filled` : "Filled in";
      const words = form.submitted ? `${filled} and submitted.` : `${filled}.`;
      return form.saved ? `${words} ${SAVED[form.saved]}` : words;
    }
    case "declined":
      return "Cancelled.";
    case "on_screen":
      return "You're doing it on the Screen.";
    case "ended":
      return "No longer needed.";
  }
}

/** What a form that ended shrinks to in a chat (GLOSSARY: Settled line), by how it ended; null
 * while it waits, is uncertain or is on the Screen. */
const ENDED: Record<
  SecureFormState,
  ((form: SecureForm) => Pick<SettledLine, "outcome" | "tone" | "detail">) | null
> = {
  waiting: null,
  uncertain: null,
  on_screen: null,
  filled: (form) => {
    const missed = (form.receipt ?? []).filter((each) => each.status !== "filled").length;
    const detail = [
      form.reason,
      missed ? `${missed} not filled` : null,
      form.saved ? SAVED[form.saved] : null,
    ];
    return {
      outcome: form.submitted ? "Submitted" : "Filled",
      tone: "success",
      detail: detail.filter(Boolean).join(" · "),
    };
  },
  declined: () => ({ outcome: "Cancelled", tone: "quiet" }),
  ended: () => ({ outcome: "No longer needed", tone: "quiet" }),
};

function settledLine(form: SecureForm): SettledLine | null {
  const ended = ENDED[form.state];
  if (!ended) return null;
  return { icon: "lock", source: siteOf(form.origin), detail: form.reason, ...ended(form) };
}

/** The page's site as a person reads it ("apollo.io"), from its origin. */
export function siteOf(origin: string): string {
  try {
    return new URL(origin).host || origin;
  } catch {
    return origin;
  }
}

/** The site's name under its subdomains ("acme-widgets" of app.acme-widgets.example): the app mark
 * Atlas knows it by, else its initial. */
export function siteName(origin: string): string {
  const labels = siteOf(origin).split(".");
  return labels.length > 1 ? (labels.at(-2) ?? "") : (labels[0] ?? "");
}

/** Whether the user still has the form to fill: it waits, or its fill's outcome is unknown. */
const awaitsUser = (form: SecureForm) => form.state === "waiting" || form.state === "uncertain";

/** One Secure Form: a row with its panel when a field is secret, else a card with its fields
 * inline. `from` names the work outside a chat (Approvals); `settles`, in a chat, shrinks one that
 * ended to its settled line. */
export function SecureFormCard({
  form,
  from,
  notNow,
  settles = false,
}: {
  form: SecureForm;
  from?: CardFrom;
  /** Outside a chat: Not now, setting the work aside until the morning; a row has Stop beside it. */
  notNow?: WorkNotNow;
  settles?: boolean;
}) {
  const settled = settles ? settledLine(form) : null;
  if (settled)
    return (
      <CardFrame label={form.reason} compact settled={settled}>
        <CardHead icon="lock" kind="Secure Form" meta={siteOf(form.origin)} />
        <CardHeading>{form.reason}</CardHeading>
        <p className="m-0 text-body text-ink-2">{settledWords(form)}</p>
      </CardFrame>
    );
  if (form.fields.some((field) => field.secret))
    return <SecureFormRow form={form} from={from} notNow={notNow} />;
  return (
    <CardFrame label={form.reason} compact>
      <div className="flex flex-col gap-3">
        <CardHead icon="lock" kind="Secure Form" from={from} meta={siteOf(form.origin)} />
        <CardHeading>{form.reason}</CardHeading>
        {form.state === "waiting" ? (
          <FormFields form={form} intro={STRAIGHT_IN} notNow={notNow} />
        ) : (
          <p className="m-0 text-body text-ink-2">{settledWords(form)}</p>
        )}
      </div>
    </CardFrame>
  );
}

/** A form with a secret field: one row, its form in a panel while Open. */
function SecureFormRow({
  form,
  from,
  notNow,
}: {
  form: SecureForm;
  from?: CardFrom;
  notNow?: WorkNotNow;
}) {
  const [panel, setPanel] = useState(false);
  const stop = useStopWork(form.task_id);
  const site = siteName(form.origin);
  const said = form.state === "waiting" ? "Opens a secure form" : settledWords(form);
  const about = from ? aboutWords(from) : null;
  return (
    <section aria-label={form.reason} className={ROW}>
      <ConnectorMark
        c={{ id: site, connector: site, monogram: site.slice(0, 1).toUpperCase() }}
        small
      />
      <div className="flex min-w-[12rem] flex-1 flex-col">
        <span className="text-body font-medium text-ink">{form.reason}</span>
        <span className="text-meta text-ink-3 [overflow-wrap:anywhere]">
          {[about, said].filter(Boolean).join(" · ")}
        </span>
      </div>
      {awaitsUser(form) && (
        <span className="flex flex-none items-center gap-1.5">
          {notNow && <NotNowKey disabled={notNow.busy} onClick={notNow.press} />}
          {/* Stop says what it does here, as on a stuck card: Atlas stops this work. */}
          {notNow && form.task_id && (
            <Button size="sm" variant="ghost" disabled={stop.busy} onClick={stop.press}>
              Stop
            </Button>
          )}
          {/* Black, like every card's main key (`CardMainKey`), the row staying compact. */}
          <Button size="sm" variant="primary" onClick={() => setPanel(true)}>
            Open
          </Button>
        </span>
      )}
      {(stop.problem ?? notNow?.problem) && (
        <div className="basis-full">
          <CardProblem>{stop.problem ?? notNow?.problem}</CardProblem>
        </div>
      )}
      <Dialog open={panel && awaitsUser(form)} onOpenChange={setPanel}>
        <DialogContent className="inset-x-0 top-[15vh] mx-auto flex max-h-[70vh] w-[min(440px,calc(100vw-32px))] flex-col gap-3 overflow-y-auto rounded-paper-2 bg-paper p-5 shadow-pop">
          <SecureFormPanel form={form} close={() => setPanel(false)} />
        </DialogContent>
      </Dialog>
    </section>
  );
}

/** Stop on a form's work off a chat: the user's Stop of its task (`task.stop`, as Task details'
 * "Stop this" sends), which stays stopped; why it didn't take, in `problem`. */
function useStopWork(taskId: string | null) {
  const engine = useEngine();
  const queries = useQueryClient();
  const { busy, problem, request } = useCardRequest();
  const notTaken = "Atlas couldn't stop this work. It stays as it was.";
  const press = () => {
    if (!taskId) return;
    void request(async () => {
      const { accepted } = await engine.once("task.stop", { task_id: taskId }).then(answerOf);
      if (!accepted) throw new Error(notTaken);
      await Promise.all([
        queries.invalidateQueries({ queryKey: EXECUTIONS }),
        queries.invalidateQueries({ queryKey: ["durable-tasks"] }),
      ]);
    }, notTaken);
  };
  return { busy, problem, press };
}

/** The panel's form; what's typed lives here, so closing the panel drops it. */
function SecureFormPanel({ form, close }: { form: SecureForm; close: () => void }) {
  const host = siteOf(form.origin);
  const cancel = useCancel(form, close);
  return (
    <>
      <CardHead icon="lock" kind="Secure Form" meta={host} />
      <DialogTitle className="m-0 font-display text-title">{form.reason}</DialogTitle>
      {form.state === "waiting" ? (
        <FormFields
          form={form}
          note={`Never shown to Atlas. Filled directly into ${host}.`}
          cancel={cancel}
        />
      ) : (
        <>
          <p className="m-0 text-body text-ink-2">{settledWords(form)}</p>
          {cancel.problem && <CardProblem>{cancel.problem}</CardProblem>}
          <CardFoot>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={cancel.busy}
              onClick={cancel.press}
            >
              Cancel
            </Button>
          </CardFoot>
        </>
      )}
    </>
  );
}

/** Cancel in a form's panel: the user's no (`secure_form.dismiss`), which ends the form and carries
 * its work on knowing they declined, then the panel closes; why it didn't take, in `problem`. */
function useCancel(form: SecureForm, close: () => void) {
  const engine = useEngine();
  const queries = useQueryClient();
  const keep = useKeepAskedCard("secure_form");
  const { busy, problem, request } = useCardRequest();
  const press = () =>
    void request(async () => {
      const { form: settled } = await engine
        .once("secure_form.dismiss", { form_id: form.id })
        .then(answerOf);
      keep(settled);
      void queries.invalidateQueries({ queryKey: EXECUTIONS });
      close();
    }, "Atlas couldn't cancel this form. It still waits.");
  return { busy, problem, press };
}

/** A waiting form's fields and Submit: `intro` above the fields, `note` beside the keys, and Cancel
 * before Submit when the form sits in a panel. */
function FormFields({
  form,
  intro,
  note,
  cancel,
  notNow,
}: {
  form: SecureForm;
  intro?: string;
  note?: string;
  cancel?: ReturnType<typeof useCancel>;
  notNow?: WorkNotNow;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const keep = useKeepAskedCard("secure_form");
  const { busy, problem, request } = useCardRequest();
  const [values, setValues] = useState<Record<string, string>>({});
  const [vault, setVault] = useState(true);
  const complete = form.fields.every((field) => (values[field.id] ?? "") !== "");
  const submit = () => {
    const sent = values;
    // Emptied as they go: nothing the user typed stays on the page once sent.
    setValues({});
    return request(async () => {
      const { form: settled } = await engine
        .once("secure_form.submit", {
          form_id: form.id,
          values: sent,
          ...(form.savable ? { saving: vault ? "vault" : "once" } : {}),
        })
        .then(answerOf);
      keep(settled);
      void queries.invalidateQueries({ queryKey: EXECUTIONS });
    }, "Atlas couldn't fill the page.");
  };
  return (
    <form
      className="flex flex-col gap-3"
      autoComplete="off"
      onSubmit={(event) => {
        event.preventDefault();
        if (complete && !busy) void submit();
      }}
    >
      {intro && !form.code_only && <p className="m-0 text-meta text-ink-3">{intro}</p>}
      {form.fields.map((field) => (
        <FieldInput
          key={field.id}
          field={field}
          value={values[field.id] ?? ""}
          disabled={busy}
          onChange={(value) => setValues((now) => ({ ...now, [field.id]: value }))}
        />
      ))}
      {form.password_rules && <p className="m-0 text-meta text-ink-3">{form.password_rules}</p>}
      {form.submit_after_fill && (
        <p className="m-0 text-meta text-ink-3">Atlas submits it once it's filled in.</p>
      )}
      {form.savable && (
        <label className="flex items-center gap-2 text-meta text-ink-2">
          <input
            type="checkbox"
            checked={vault}
            disabled={busy}
            onChange={(event) => setVault(event.target.checked)}
          />
          Save to the Vault
        </label>
      )}
      {(problem || cancel?.problem || notNow?.problem) && (
        <CardProblem>{problem || cancel?.problem || notNow?.problem}</CardProblem>
      )}
      <CardFoot menu={note && <span className="text-meta text-ink-3">{note}</span>}>
        {notNow && <NotNowKey disabled={notNow.busy} onClick={notNow.press} />}
        {cancel && (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={busy || cancel.busy}
            onClick={cancel.press}
          >
            Cancel
          </Button>
        )}
        <CardMainKey type="submit" disabled={busy || cancel?.busy || !complete}>
          Submit
        </CardMainKey>
      </CardFoot>
    </form>
  );
}

function FieldInput({
  field,
  value,
  disabled,
  onChange,
}: {
  field: SecureFormField;
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <label className="flex flex-col gap-1 text-meta font-medium text-ink-2">
      {field.label}
      <input
        className="rounded-inset border border-hair bg-paper px-3 py-2 text-body text-ink outline-none focus-visible:ring-2 focus-visible:ring-ink/30"
        type={field.secret ? "password" : "text"}
        autoComplete={field.kind === "otp" ? "one-time-code" : "off"}
        inputMode={field.kind === "otp" ? "numeric" : undefined}
        spellCheck={false}
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}
