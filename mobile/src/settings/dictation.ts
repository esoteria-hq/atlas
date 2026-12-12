import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAtlas } from "../runtime";

const key = "hide-dictation";
const queryKey = ["local", key];
export function useDictation() {
  const { cache } = useAtlas();
  const client = useQueryClient();
  const { data: visible } = useQuery({
    queryKey,
    enabled: false,
    initialData: () => !cache.get(key),
  });
  return {
    visible,
    change: (show: boolean) => {
      cache.set(key, show ? null : "1");
      client.setQueryData(queryKey, show);
    },
  };
}
