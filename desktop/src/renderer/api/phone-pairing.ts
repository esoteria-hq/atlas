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
    refetchInterval: scanning ? 2_000 : false,
    gcTime: 0,
  });
}
