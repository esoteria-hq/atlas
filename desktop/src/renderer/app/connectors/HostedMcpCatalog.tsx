// Hosted app tiles share the business-category groups and retain engine-owned availability.
import type { McpPresetView } from "../../../contract/generated";
import { AppTile, ConnectorMark, type Place } from "./connector-parts";
import { NOT_SWITCHED_ON } from "./connector-words";

export function HostedMcpTile({
  preset,
  place,
  offline,
  onConnect,
}: {
  preset: McpPresetView;
  place: Place;
  offline: boolean;
  onConnect: (preset: McpPresetView) => void;
}) {
  return (
    <AppTile
      name={preset.name}
      place={place}
      mark={
        <ConnectorMark
          c={{ id: preset.service_id, monogram: preset.name.slice(0, 2).toUpperCase() }}
          {...(place.card ? { size: "xl" } : {})}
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
