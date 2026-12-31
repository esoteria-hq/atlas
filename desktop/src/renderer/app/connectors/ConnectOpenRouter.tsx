// Connecting OpenRouter for pictures by signing in, with no key to copy: one window for Make, a
// chat's Image model card and Settings › Image. It says what a picture costs and who is paid before
// the user leaves, waits while they are on OpenRouter's page, and says what is left once they are
// back (docs/adr/2026-12-23-openrouter-connects-by-signing-in.md).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import type { ImageModelView, ImageView } from "../../../contract/generated";
import { answerOf, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { IMAGE_KEY, imageQuery, openImageSignIn, signInModel } from "../../api/image";
import { Modal } from "../../components/modal";
import { Button } from "../../components/ui/button";
import { WorkingDots } from "../../components/working-dots";
import { attempt } from "../../lib/attempt";
import { ConnectorMark, type Fact, Kv } from "./connector-parts";

/** The window, and what opens it. It stays through its host's own changes, so render it at the
 * host's root. */
export function useConnectOpenRouter(): { open: () => void; connecting: ReactNode } {
  const [shown, setShown] = useState(false);
  return {
    open: () => setShown(true),
    connecting: shown ? <ConnectOpenRouter onClose={() => setShown(false)} /> : null,
  };
}

/** The key that opens it, which says so while the user is on OpenRouter's page. */
export function connectWords(model: ImageModelView): string {
  const { name, sign_in: signIn } = model.provider;
  return signIn?.waiting ? `Waiting for ${name}` : `Connect ${name}`;
}

function ConnectOpenRouter({ onClose }: { onClose: () => void }) {
  const engine = useEngine();
  const queries = useQueryClient();
  const view = useQuery(imageQuery(engine)).data;
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [shownAs, setShownAs] = useState<string | null>(null);
  const model = signInModel(view);
  const signIn = model?.provider.sign_in;
  if (!view || !model || !signIn) return null;
  const { name } = model.provider;

  const go = async () => {
    setBusy(true);
    setFailed(null);
    const opened = await attempt(openImageSignIn(engine));
    if (opened.ok) setShownAs(opened.value);
    else setFailed(reason(opened.error));
    await queries.invalidateQueries({ queryKey: IMAGE_KEY });
    setBusy(false);
  };

  const stop = async () => {
    setBusy(true);
    const stopped = await attempt(
      engine.once("image.cancel_sign_in", { provider: "openrouter" }).then(answerOf),
    );
    setBusy(false);
    if (!stopped.ok) return setFailed(reason(stopped.error));
    queries.setQueryData(IMAGE_KEY, stopped.value);
    onClose();
  };

  if (model.provider.key_from !== null) return <Connected view={view} onClose={onClose} />;

  const trouble = failed ?? signIn.problem;
  const alert = trouble && (
    <p role="alert" className="m-0 text-body text-ink">
      {trouble}
    </p>
  );
  if (signIn.waiting)
    return (
      <Modal
        size="sm"
        title={`Waiting for ${name}`}
        onClose={onClose}
        foot={
          <>
            <Button variant="ghost" disabled={busy} onClick={() => void stop()}>
              Stop waiting
            </Button>
            <Button variant="quiet" disabled={busy} onClick={() => void go()}>
              Open the page again
            </Button>
          </>
        }
      >
        <div className="flex items-start gap-2.5 text-body">
          <span className="flex h-[1.55em] flex-none items-center">
            <WorkingDots />
          </span>
          <p className="m-0 min-w-0">
            Press Authorize on the page in your browser.
            {shownAs && ` It shows Atlas as ${shownAs}, which is Atlas's own address.`}
          </p>
        </div>
        <p className="m-0 text-meta text-ink-3">
          New to {name}? It asks you to make an account first. If the page to authorize Atlas
          doesn't come after that, open it again from here.
        </p>
        {alert}
      </Modal>
    );

  const facts: Fact[] = [
    ["camera", "Makes", `Your pictures, with ${model.name}, ${model.price}.`],
    ["finance", "You pay", signIn.pays],
    ["shield", "Asks you", signIn.asks],
    ["doc", "Gets", "The description of each picture, and any you give it to change."],
  ];
  return (
    <Modal
      title={`Connect ${name}`}
      mark={<ConnectorMark c={{ id: model.provider.id, monogram: name }} />}
      onClose={onClose}
      foot={
        <>
          <Button variant="quiet" onClick={onClose}>
            Not now
          </Button>
          <Button variant="primary" disabled={busy} onClick={() => void go()}>
            Continue to {name}
          </Button>
        </>
      }
    >
      {alert || (
        <p className="m-0 text-body">
          {name} opens in your browser and makes Atlas a key, so there is none to copy.
        </p>
      )}
      <Kv rows={facts} />
    </Modal>
  );
}

function Connected({ view, onClose }: { view: ImageView; onClose: () => void }) {
  const model = signInModel(view);
  if (!model) return null;
  const { credit } = view;
  const maker = view.models.find((each) => each.id === view.chosen);
  const makes =
    maker && maker.id !== model.id
      ? `${maker.name} still makes your pictures. Change that in Settings › Models › Image.`
      : `${model.name} makes your pictures now.`;
  return (
    <Modal
      size="sm"
      title={`${model.provider.name} is connected`}
      onClose={onClose}
      foot={
        credit ? (
          <>
            <Button variant="quiet" onClick={onClose}>
              Later
            </Button>
            <Button variant="primary" onClick={() => window.atlas.links.open(credit.at)}>
              {credit.key}
            </Button>
          </>
        ) : (
          <Button variant="primary" onClick={onClose}>
            Done
          </Button>
        )
      }
    >
      <p className="m-0 text-body">{credit ? credit.said : makes}</p>
    </Modal>
  );
}
