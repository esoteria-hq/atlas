// The fake engine's Secure Forms, as atlas/api/secure_forms.py carries them out, kept as asked
// cards (`fake-asked-cards.ts`): a run asks for one (`ask`, published as `secure_form.card`); Submit fills every field (each value the desktop
// sent kept in `received`, as the engine holds it in memory only), keeps a login in the Vault or
// uses it once as the user chose (`saved`), and carries the chat on, settling it once. Cancel sends
// `secure_form.dismiss`, which settles it declined and carries the chat on; the engine still
// answers `secure_form.on_screen`, which the desktop no longer sends; `decline` settles a form
// declined from elsewhere. A background run's form is also on its
// work's card (`ExecutionCard.secure_forms`), which a settling changes too.
import {
  RPC_ERROR_CODES,
  type SecureForm,
  type SecureFormState,
  type SecureFormSubmitParams,
} from "../../src/contract/generated";
import { FakeAskedCards } from "./fake-asked-cards";
import type { FakeEngine } from "./fake-engine";

type Handlers = FakeEngine["handlers"];
type Method =
  "secure_form.list" | "secure_form.submit" | "secure_form.dismiss" | "secure_form.on_screen";

export class FakeSecureForms {
  private readonly asked: FakeAskedCards<SecureForm>;
  /** Every chat's forms, oldest first. */
  get forms(): SecureForm[] {
    return this.asked.cards;
  }
  /** What each Submit sent, by form: the only place a value goes. */
  readonly received: SecureFormSubmitParams[] = [];
  /** A submit whose fill may have happened but whose receipt never came back. */
  uncertainSubmission = false;

  constructor(private readonly engine: FakeEngine) {
    this.asked = new FakeAskedCards((form) =>
      engine.publish(form.session_id, "secure_form.card", { form }),
    );
  }

  /** A run asked for `form` (right after its request_user_form step). */
  ask(form: Omit<SecureForm, "state" | "asked_at">): SecureForm {
    return this.asked.ask({ ...form, state: "waiting", asked_at: 1_791_550_000 });
  }

  /** The form was declined elsewhere (`secure_form.dismiss` from another client). */
  decline(formId: string): void {
    const form = this.waiting(formId, true);
    if (!form) throw new Error(`No Secure Form ${formId} waits.`);
    this.settle(form, "declined");
  }

  private settle(form: SecureForm, state: SecureFormState): SecureForm {
    form.state = state;
    form.settled_at = state === "uncertain" ? null : 1_791_550_060;
    for (const work of this.engine.executions.values())
      work.secure_forms = work.secure_forms?.map((each) =>
        each.id === form.id ? structuredClone(form) : each,
      );
    return this.asked.changed(form);
  }

  readonly handlers: Pick<Handlers, Method> = {
    "secure_form.list": ({ session_id }, { answer }) =>
      answer({ forms: this.asked.of(session_id) }),
    "secure_form.submit": (params, { answer, refuse }) => {
      const form = this.waiting(params.form_id);
      if (!form) return refuse(NO_LONGER);
      this.received.push(structuredClone(params));
      if (this.uncertainSubmission) {
        this.settle(form, "uncertain");
        return refuse({
          code: RPC_ERROR_CODES.UNAVAILABLE,
          message: "The fill outcome is unknown. Check the page on the Screen before continuing.",
        });
      }
      form.receipt = form.fields.map((field) => ({ id: field.id, status: "filled", detail: "" }));
      form.submitted = form.submit_after_fill;
      if (form.login) form.saved = form.savable ? (params.saving ?? "vault") : "once";
      form.savable = false;
      answer({ form: this.settle(form, "filled") });
      this.engine.repReplied(form.session_id, "Filled in the form.");
    },
    "secure_form.dismiss": ({ form_id }, { answer, refuse }) => {
      const form = this.waiting(form_id, true);
      if (!form) return refuse(NO_LONGER);
      answer({ form: this.settle(form, "declined") });
      this.engine.repReplied(form.session_id, "Not now.");
    },
    "secure_form.on_screen": ({ form_id }, { answer, refuse }) => {
      const form = this.waiting(form_id, true);
      if (!form) return refuse(NO_LONGER);
      this.engine.screenControl.push({ asked: "take_over", session: form.session_id });
      this.engine.publish(form.session_id, "computer.update", {
        state: "rep_has_control",
        text: "You have the cloud computer",
        page_title: null,
        page_url: null,
        route: "cloud",
        held_by: "user",
        lifecycle: "ready",
      });
      answer({ form: this.settle(form, "on_screen") });
    },
  };

  private waiting(formId: string, allowUncertain = false): SecureForm | undefined {
    return this.asked.find(
      formId,
      (form) => form.state === "waiting" || (allowUncertain && form.state === "uncertain"),
    );
  }
}

const NO_LONGER = {
  code: RPC_ERROR_CODES.INVALID_PARAMS,
  message: "This Secure Form no longer waits.",
};
