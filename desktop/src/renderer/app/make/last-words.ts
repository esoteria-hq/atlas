// What Atlas said last in a make's chat, for a make or a change that brought nothing.
import { useQuery } from "@tanstack/react-query";
import { useEngine } from "../../api/engine-context";
import { firstSentence } from "./make-words";

export function useLastWords(session: string | null, ended: boolean): string | null {
  const engine = useEngine();
  const read = useQuery({
    queryKey: ["make-last-words", session],
    enabled: ended && !!session,
    queryFn: async () => {
      const { messages } = await engine.request("session.history", {
        session_id: session ?? "",
        turns: 1,
      });
      const said = messages.filter((message) => message.role === "atlas").at(-1)?.text ?? "";
      return said.trim() ? firstSentence(said) : null;
    },
  });
  return read.data ?? null;
}
