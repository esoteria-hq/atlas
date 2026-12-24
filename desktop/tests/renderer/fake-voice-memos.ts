// Fake voice memo and read-aloud RPC handlers for renderer tests.
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export function voiceMemoHandlers(
  engine: Pick<FakeEngine, "voiceMemos" | "voiceMemoRefusal" | "readAloudRefusal">,
): Pick<FakeEngine["handlers"], "voice_memo.segments" | "voice_memo.audio" | "voice.read_aloud"> {
  return {
    "voice_memo.segments": ({ tool_call_id }, { answer, refuse }) => {
      const memo = engine.voiceMemos[tool_call_id];
      if (!memo)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "No voice memo was sent there.",
        });
      answer(memo);
    },
    "voice_memo.audio": ({ tool_call_id, segment }, { answer, refuse }) => {
      const words = engine.voiceMemos[tool_call_id]?.segments[segment];
      if (engine.voiceMemoRefusal !== null || words === undefined)
        return refuse({
          code: RPC_ERROR_CODES.UNAVAILABLE,
          message: engine.voiceMemoRefusal ?? "The memo has no such stretch.",
        });
      answer({ data: btoa(words), media_type: "audio/mpeg" });
    },
    "voice.read_aloud": ({ text, segment = 0 }, { answer, refuse }) => {
      if (engine.readAloudRefusal !== null)
        return refuse({
          code: RPC_ERROR_CODES.UNAVAILABLE,
          message: engine.readAloudRefusal,
        });
      const cleaned = text.trim();
      if (!cleaned)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "Nothing to read aloud.",
        });
      const chunks = cleaned.length > 280 ? [cleaned.slice(0, 280), cleaned.slice(280)] : [cleaned];
      const spoken = chunks[segment];
      if (spoken === undefined)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "No such speech stretch.",
        });
      answer({
        data: btoa(spoken),
        media_type: "audio/mpeg",
        segment,
        total_segments: chunks.length,
        truncated: false,
      });
    },
  };
}
