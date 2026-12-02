// Hosted app tiles share the business-category grid and retain engine-owned availability.
import type { McpPresetView } from "../../../contract/generated";
import { AppTile, ConnectorMark } from "./connector-parts";
import { NOT_SWITCHED_ON } from "./connector-words";

export function HostedMcpTile({
  preset,
  offline,
  onConnect,
}: {
  preset: McpPresetView;
  offline: boolean;
  onConnect: (preset: McpPresetView) => void;
}) {
  return (
    <AppTile
      name={preset.name}
      mark={
        <ConnectorMark
          c={{ id: preset.service_id, monogram: preset.name.slice(0, 2).toUpperCase() }}
        />
      }
      line={preset.offered ? preset.about : (preset.problem ?? NOT_SWITCHED_ON)}
      locked={!preset.offered}
      connect={
        preset.offered
          ? {
              label: `Connect ${preset.name}`,
              onClick: () => onConnect(preset),
              disabled: offline,
            }
          : null
      }
    />
  );
}
