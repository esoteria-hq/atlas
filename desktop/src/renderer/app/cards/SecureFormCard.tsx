// The Secure Form: what the user types goes straight into a field on the cloud computer's page.
// Cancel ends the form (docs/adr/2026-12-01-cancel-on-a-secure-form-ends-it.md).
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

export const STRAIGHT_IN =
  "What you type goes straight into the page on your cloud computer. Atlas never sees it.";

const ROW =
  "flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[10px] bg-paper-2 px-3 py-2.5 shadow-sheet";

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
  from?: CardFrom;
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
      <Dialog open={panel && awaitsUser(form)} onOpenChange={setPanel}>
        <DialogContent className="inset-x-0 top-[15vh] mx-auto flex max-h-[70vh] w-[min(440px,calc(100vw-32px))] flex-col gap-3 overflow-y-auto rounded-paper-2 bg-paper p-5 shadow-pop">
          <SecureFormPanel form={form} close={() => setPanel(false)} />
        </DialogContent>
      </Dialog>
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
