// Settings › Computer, what an engineer sets for a whole company: private networks, their own
// certificates, and how news from the apps reaches Atlas. Folded, since most never need it.
import { useQuery } from "@tanstack/react-query";
import { atlasPlaceQuery } from "../../api/self-hosted";
import { onTheWeb } from "../../lib/platform";
import { useOffline } from "../../store/reach";
import { PrivateNetworkSection } from "./PrivateNetworkSection";
import { Fold } from "./settings-parts";
import { SelfHostedWebhooks } from "./WhereAtlasRunsTab";

export function ComputerAdvanced() {
  const offline = useOffline();
  const place = useQuery({ ...atlasPlaceQuery(), enabled: !onTheWeb() }).data;
  // Esoteria's own server has its webhooks already: they are a self-hosted Atlas's to set.
  const own = !!place && place.on !== "esoteria" && place.on !== "nowhere";
  return (
    <Fold
      title="Advanced"
      state={
        own ? "Private network, certificates and webhooks" : "Private network and certificates"
      }
    >
      <PrivateNetworkSection offline={offline} />
      {own && <SelfHostedWebhooks />}
    </Fold>
  );
}
