import { test } from "node:test";
import assert from "node:assert/strict";
import { QueryClient } from "@tanstack/react-query";
import { RPC_ERROR_CODES } from "../../desktop/src/contract/generated";
import { createStorage, namespace } from "../src/cache";
import { EngineError } from "../src/engine";
import { snapshot } from "../src/sync/pages";
import { forgetChat, sessionMissing } from "../src/chat/removal";

test("only a confirmed missing session clears the saved chat, its previews and its draft", async () => {
  const cache = namespace(createStorage(), "phone");
  const queries = new QueryClient();
  queries.setQueryDefaults(["chats"], { meta: { cache: true }, retry: false });
  const queryKey = ["chats", "deleted", "history"];
  queries.setQueryData(queryKey, { pages: [{ messages: ["private reply"] }] });
  queries.setQueryData(["chats", "other", "history"], "keep reply");
  const sessions = [{ id: "deleted", preview: "private" }, { id: "other" }];
  queries.setQueryData(["chats", "list", ""], sessions);
  queries.setQueryData(["chats", "home"], { sessions });
  cache.set("pages.v2", snapshot(queries));
  cache.set("chat.draft.deleted", "unsent");
  cache.set("chat.draft.other", "keep draft");

  for (const code of [null, RPC_ERROR_CODES.SESSION_NOT_FOUND]) {
    const error = await queries
      .fetchQuery({
        queryKey,
        queryFn: async () => {
          throw new EngineError(code, "No session 'deleted'.");
        },
      })
      .catch((e: unknown) => e);
    assert.equal(sessionMissing(error), code !== null);
    if (sessionMissing(error)) forgetChat(queries, cache, "deleted");
    if (code === null) {
      assert.match(snapshot(queries)!, /private reply/);
      assert.equal(cache.get("chat.draft.deleted"), "unsent");
    }
  }
  assert.equal(queries.getQueryData(queryKey), undefined);
  assert.equal(cache.get("chat.draft.deleted"), null);
  assert.equal(cache.get("chat.draft.other"), "keep draft");
  for (const saved of [cache.get("pages.v2"), snapshot(queries)]) {
    assert.doesNotMatch(saved!, /private|deleted/);
    assert.match(saved!, /keep reply/);
  }
  queries.clear();
});
