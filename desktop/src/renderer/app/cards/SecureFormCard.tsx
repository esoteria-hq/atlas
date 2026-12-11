// The Secure Form: Atlas asks the user to type a password, code, card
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
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { ConnectorMark } from "../connectors/connector-parts";
import type { WorkNotNow } from "./use-card-attention";
import { NotNowKey } from "../../components/not-now-key";
import { useCardRequest } from "./use-card-request";

export const STRAIGHT_IN =
  "What you type goes straight into the page on your cloud computer. Atlas never sees it.";

const ROW =
  "flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[14px] bg-paper-2 px-3.5 py-3 shadow-(--shadow-card)";

const SAVED: Record<SecureFormSaving, string> = {
  vault: "Saved to your Vault.",
  once: "Used once, not saved.",
};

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

/** What a form that ended shrinks to in a chat, by how it ended; null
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

export function siteOf(origin: string): string {
  try {
    return new URL(origin).host || origin;
  } catch {
    return origin;
  }
}

export function siteName(origin: string): string {
  const labels = siteOf(origin).split(".");
  return labels.length > 1 ? (labels.at(-2) ?? "") : (labels[0] ?? "");
}

const awaitsUser = (form: SecureForm) => form.state === "waiting" || form.state === "uncertain";

export function SecureFormCard({
  form,
  from,
  notNow,
  settles = false,
}: {
  form: SecureForm;
  from?: CardFrom | undefined;
  notNow?: WorkNotNow | undefined;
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
      <CardHead icon="lock" kind="Secure Form" from={from ?? null} meta={siteOf(form.origin)} />
      <CardHeading>{form.reason}</CardHeading>
      {form.state === "waiting" ? (
        <FormFields form={form} intro={STRAIGHT_IN} notNow={notNow} />
      ) : form.state === "uncertain" ? (
        <UncertainInlineForm form={form} notNow={notNow} />
      ) : (
        <p className="m-0 text-body text-ink-2">{settledWords(form)}</p>
      )}
    </CardFrame>
  );
}

function UncertainInlineForm({
  form,
  notNow,
}: {
  form: SecureForm;
  notNow?: WorkNotNow | undefined;
}) {
  const cancel = useCancel(form, () => undefined);
  const stop = useStopWork(form.task_id);
  const problem = cancel.problem ?? stop.problem ?? notNow?.problem;
  const busy = cancel.busy || stop.busy || !!notNow?.busy;
  return (
    <>
      <p className="m-0 text-body text-ink-2">{settledWords(form)}</p>
      {problem && <CardProblem>{problem}</CardProblem>}
      <CardFoot>
        {notNow && <NotNowKey disabled={busy} onClick={notNow.press} />}
        {notNow && form.task_id && (
          <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={stop.press}>
            Stop
          </Button>
        )}
        <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={cancel.press}>
          Cancel
        </Button>
      </CardFoot>
    </>
  );
}

function SecureFormRow({
  form,
  from,
  notNow,
}: {
  form: SecureForm;
  from?: CardFrom | undefined;
  notNow?: WorkNotNow | undefined;
}) {
  const [panel, setPanel] = useState(false);
  const stop = useStopWork(form.task_id);
  const site = siteName(form.origin);
  const said = form.state === "waiting" ? "Opens a secure form" : settledWords(form);
  const about = from ? aboutWords(from) : null;
  return (
    <section aria-label={form.reason} className={ROW}>
      <ConnectorMark c={{ id: site, monogram: site.slice(0, 1).toUpperCase() }} small />
      <div className="flex min-w-[12rem] flex-1 flex-col">
        <span className="text-body font-medium text-ink">{form.reason}</span>
        <span className="text-meta text-ink-3 [overflow-wrap:anywhere]">
          {[about, said].filter(Boolean).join(" · ")}
        </span>
      </div>
      {awaitsUser(form) && (
        <span className="flex flex-none items-center gap-1.5">
          {notNow && <NotNowKey disabled={notNow.busy} onClick={notNow.press} />}
          {notNow && form.task_id && (
            <Button size="sm" variant="ghost" disabled={stop.busy} onClick={stop.press}>
              Stop
            </Button>
          )}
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
      {panel && awaitsUser(form) && <SecureFormPanel form={form} close={() => setPanel(false)} />}
    </section>
  );
}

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

function SecureFormPanel({ form, close }: { form: SecureForm; close: () => void }) {
  const host = siteOf(form.origin);
  const submit = useCardRequest();
  const cancel = useCancel(form, close);
  const busy = submit.busy || cancel.busy;
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !busy) close();
      }}
    >
      <DialogContent className="inset-x-0 top-[15vh] mx-auto flex max-h-[70vh] w-[min(440px,calc(100vw-32px))] flex-col gap-3 overflow-y-auto rounded-paper-2 bg-paper p-5 shadow-pop">
        <CardHead icon="lock" kind="Secure Form" meta={host} />
        <DialogTitle className="m-0 font-display text-title">{form.reason}</DialogTitle>
        {form.state === "waiting" ? (
          <FormFields
            form={form}
            note={`Never shown to Atlas. Filled directly into ${host}.`}
            cancel={cancel}
            request={submit}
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
                disabled={busy}
                onClick={cancel.press}
              >
                Cancel
              </Button>
            </CardFoot>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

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

function initialValues(fields: SecureFormField[]): Record<string, string> {
  const initial: Record<string, string> = {};
  for (const field of fields) {
    if (!field.secret && field.default_value) initial[field.id] = field.default_value;
  }
  return initial;
}

function FormFields({
  form,
  intro,
  note,
  cancel,
  notNow,
  request: sharedRequest,
}: {
  form: SecureForm;
  intro?: string | undefined;
  note?: string | undefined;
  cancel?: ReturnType<typeof useCancel> | undefined;
  notNow?: WorkNotNow | undefined;
  request?: ReturnType<typeof useCardRequest> | undefined;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const keep = useKeepAskedCard("secure_form");
  const ownRequest = useCardRequest();
  const { busy, problem, request } = sharedRequest ?? ownRequest;
  const working = busy || !!cancel?.busy;
  const [values, setValues] = useState<Record<string, string>>(() => initialValues(form.fields));
  const [vault, setVault] = useState(true);
  const complete = form.fields.every((field) => (values[field.id] ?? "") !== "");
  const submit = () => {
    const sent = values;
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
        if (complete && !working) void submit();
      }}
    >
      {intro && !form.code_only && <p className="m-0 text-meta text-ink-3">{intro}</p>}
      {form.fields.map((field) => (
        <FieldInput
          key={field.id}
          field={field}
          value={values[field.id] ?? ""}
          disabled={working}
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
            disabled={working}
            onChange={(event) => setVault(event.target.checked)}
          />
          Save to the Vault
        </label>
      )}
      {(problem || cancel?.problem || notNow?.problem) && (
        <CardProblem>{problem || cancel?.problem || notNow?.problem}</CardProblem>
      )}
      <CardFoot
        menu={
          note && (
            <span className="flex items-center gap-1.5 text-meta text-ink-3">
              <Icon name="shield" size="s" className="flex-none" />
              {note}
            </span>
          )
        }
      >
        {notNow && <NotNowKey disabled={notNow.busy} onClick={notNow.press} />}
        {cancel && (
          <Button type="button" size="sm" variant="ghost" disabled={working} onClick={cancel.press}>
            Cancel
          </Button>
        )}
        <CardMainKey type="submit" disabled={working || !complete}>
          {busy ? "Filling…" : "Submit"}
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
