// Run it now that needs a connector first (a brief with no calendar): a Connect card in the one
// card frame, Atlas's sentence as its why, Connect opening that connector's own steps on
// Connectors, and Not now putting it away until the rep asks again.
import { useState } from "react";
import { useConnectors } from "../../api/connectors";
import {
  CARD_KIND,
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
} from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { CategoryTag } from "../approvals";

/** What Run it now needs connected: the connector (`"google"`) and why, in Atlas's words. */
export interface ConnectFirst {
  connector: string;
  why: string;
}

export function ConnectToRun({ connect }: { connect: ConnectFirst }) {
  const nav = useNavigator();
  const [away, setAway] = useState(false);
  const named = useConnectors().data?.connectors.find(
    (each) => (each.connector ?? each.id) === connect.connector,
  )?.name;
  const name = named ?? connect.connector.charAt(0).toUpperCase() + connect.connector.slice(1);
  if (away) return null;
  const heading = `Connect ${name}`;
  return (
    <CardFrame label={heading}>
      <CardHead icon="plug" kind={CARD_KIND.connect} tag={<CategoryTag />} />
      <CardHeading>{heading}</CardHeading>
      <p className="m-0 whitespace-pre-wrap text-ink-2">{connect.why}</p>
      <CardFoot>
        <Button size="sm" variant="ghost" onClick={() => setAway(true)}>
          Not now
        </Button>
        <CardMainKey onClick={() => nav.go("connectors", { id: connect.connector })}>
          <Icon name="plug" size="s" />
          Connect
        </CardMainKey>
      </CardFoot>
    </CardFrame>
  );
}
