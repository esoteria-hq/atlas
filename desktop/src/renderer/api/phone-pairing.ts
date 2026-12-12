import { useQuery } from "@tanstack/react-query";
import type { AtlasBridge } from "../../preload/bridge";

export function usePairedDevices(
  bridge: NonNullable<AtlasBridge["phonePairing"]>,
  address: string,
  scanning: boolean,
) {
  return useQuery({
    queryKey: ["paired-devices", address],
    queryFn: () => bridge.list(),
    refetchInterval: ({ state: { data } }) =>
      scanning || (data?.canManage && data.devices.length > 0) ? 2_000 : false,
    gcTime: 0,
  });
}
