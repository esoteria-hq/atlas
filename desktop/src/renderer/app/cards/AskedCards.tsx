// The asked cards under one of Atlas's replies in a chat: those whose
// asking call the reply holds, in `ASKED_ORDER`, each kind's oldest first, each drawn by its own
// component. Reading them and keeping them live is `api/asked-cards.ts`'s.
import type { ReactNode } from "react";
import {
  ASKED_ORDER,
  type AskedCardName,
  type AskedCards,
  useAskedCards,
} from "../../api/asked-cards";
import { ConnectCardInChat } from "./ConnectCard";
import { ModelSetupCardInChat } from "./ModelSetupCard";
import { OnePasswordLoginCard } from "./OnePasswordLoginCard";
import { SavedLoginInChat } from "./SavedLoginRow";
import { SecretRequestCard } from "./SecretRequestCard";
import { SecureFormCard } from "./SecureFormCard";
import { ViewInChat } from "../views/ViewCard";

const DRAWN: { [Name in AskedCardName]: (props: { card: AskedCards[Name] }) => ReactNode } = {
  saved_login: ({ card }) => <SavedLoginInChat row={card} />,
  connect: ({ card }) => <ConnectCardInChat card={card} />,
  model_setup: ({ card }) => <ModelSetupCardInChat card={card} />,
  mcp_app: ({ card }) => <ViewInChat shown={card} />,
  secure_form: ({ card }) => <SecureFormCard form={card} settles />,
  secret_request: ({ card }) => <SecretRequestCard request={card} />,
  onepassword_login: ({ card }) => <OnePasswordLoginCard card={card} />,
};

export function AskedCardsFor({
  sessionId,
  callIds,
}: {
  sessionId: string | null;
  callIds: readonly string[];
}) {
  if (callIds.length === 0) return null;
  return ASKED_ORDER.map((name) => (
    <AskedCardsOf key={name} name={name} sessionId={sessionId} callIds={callIds} />
  ));
}

function AskedCardsOf<Name extends AskedCardName>({
  name,
  sessionId,
  callIds,
}: {
  name: Name;
  sessionId: string | null;
  callIds: readonly string[];
}) {
  const cards = useAskedCards(name, sessionId).filter((card) =>
    callIds.includes(card.tool_call_id),
  );
  const Drawn: (props: { card: AskedCards[Name] }) => ReactNode = DRAWN[name];
  return cards.map((card) => <Drawn key={card.id} card={card} />);
}
