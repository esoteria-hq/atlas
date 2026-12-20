// Connectors: what Atlas can see, the apps it reads and the ones to add.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsScreen.tsx.
import { Page } from "../../components/page";
import { useScreenMeta } from "../shell/screen-meta";
import { ConnectorsContent, ConnectorsLine, useConnectorsPageState } from "./ConnectorsBody";
import { AddCustomConnector } from "./CustomMcp";
import { OtherWaysIn } from "./OtherWaysIn";

export function ConnectorsPage() {
  useScreenMeta({ crumbs: [["Connectors"]] });
  const state = useConnectorsPageState();
  return (
    <Page
      title="Connectors"
      right={<AddCustomConnector />}
      stats={state.headerStats}
      line={
        state.read.isError && !state.local.length ? undefined : (
          <ConnectorsLine
            list={state.list}
            custom={state.customs}
            loading={state.read.isPending}
            failed={state.read.isError}
            offline={state.offline}
            onRetry={() => void state.read.refetch()}
          />
        )
      }
    >
      <ConnectorsContent state={state} after={<OtherWaysIn />} />
    </Page>
  );
}
