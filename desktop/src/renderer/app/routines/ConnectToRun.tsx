// Run it now that needs a connector first: a Connect card, with Not now putting it away until asked
// again.
import { useState } from "react";
import { connectorId, useConnectors } from "../../api/connectors";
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

export interface ConnectFirst {
  connector: string;
  why: string;
}

export function ConnectToRun({ connect }: { connect: ConnectFirst }) {
  const nav = useNavigator();
  const [away, setAway] = useState(false);
  const named = useConnectors().data?.connectors.find(
    (each) => connectorId(each) === connect.connector,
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
