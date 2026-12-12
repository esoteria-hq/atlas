import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { useFocusEffect, useNavigation } from "expo-router";
import { AppState } from "react-native";
import { hold, waitsForUndo } from "./details";
import { randomUUID } from "expo-crypto";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  ApprovalCard,
  ApprovalDecision,
  ApprovalEdits,
} from "../../../desktop/src/contract/generated";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { decide, pendingKey, receipt } from "./actions";
import { partition } from "./queue";

export function useApprovals() {
  const { engine, online } = useAtlas();
  return useQuery({
    queryKey: ["approvals", "queue"],
    enabled: online,
    queryFn: async () => {
      const [active, saved] = await Promise.all([
        engine.request("approval.list", { include_recent: true }),
        engine.request("approval.list", { set_aside: true }),
      ]);
      return partition(active.cards, saved.cards);
    },
  });
}

type Press = {
  cards: ApprovalCard[];
  decision: ApprovalDecision;
  edits?: ApprovalEdits;
};

export function usePress(changed = false) {
  const atlas = useAtlas();
  const client = useQueryClient();
  const active = useRef(false);
  const mutation = useMutation({
    mutationFn: ({ cards, decision, edits }: Press) =>
      decide(atlas, cards, decision, randomUUID(), edits),
    onSettled: async () => {
      await client.invalidateQueries({ queryKey: ["approvals"] });
      active.current = false;
    },
  });
  const navigation = useNavigation();
  const waiting = useRef<(() => void) | null>(null);
  const [seconds, count] = useState(0);
  const undo = useCallback(() => {
    if (!waiting.current) return;
    waiting.current();
    waiting.current = null;
    active.current = false;
    count(0);
  }, []);
  useLayoutEffect(() => {
    if (changed || !atlas.online) undo();
  }, [changed, atlas.online, undo]);
  useFocusEffect(
    useCallback(() => {
      const listener = AppState.addEventListener("change", (state) => {
        if (state !== "active") undo();
      });
      return () => {
        listener.remove();
        undo();
      };
    }, [undo]),
  );
  return {
    ...mutation,
    seconds,
    undo,
    send: (press: Press) => {
      if (!atlas.online || active.current || !press.cards.length) return;
      const delay = waitsForUndo(press.cards[0].kind, press.decision);
      if (delay && changed) return;
      active.current = true;
      if (!delay) {
        mutation.mutate(press);
        return;
      }
      waiting.current = hold(
        delay,
        () => {
          if (
            !navigation.isFocused() ||
            AppState.currentState !== "active" ||
            atlas.engine.state !== "open"
          )
            return undo();
          waiting.current = null;
          count(0);
          mutation.mutate(press);
        },
        count,
      );
    },
  };
}

export function useConfirmation(cardId: string) {
  const atlas = useAtlas();
  const client = useQueryClient();
  const id = atlas.cache.get(pendingKey(cardId));
  const query = useQuery({
    queryKey: ["decision", cardId, id],
    enabled: !!id && atlas.online,
    queryFn: async () => {
      const result = await receipt(atlas, cardId);
      if (result?.card)
        await client.invalidateQueries({ queryKey: ["approvals"] });
      return result;
    },
    refetchInterval: 5000,
  });
  return { pending: !!id, check: () => void query.refetch() };
}

export function useEditingHold(approval_id: string, editing: boolean) {
  const { engine, online } = useAtlas();
  useEffect(() => {
    if (!editing || !online) return;
    const editor = randomUUID();
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const renew = async () => {
      let delay = 5000;
      try {
        const result = answerOf(
          await engine.once("approval.editing", {
            approval_id,
            editor,
            editing: true,
          }),
        );
        if (result.held_for_seconds <= 0) return;
        delay = (result.held_for_seconds * 1000) / 3;
      } catch {
        /* Retry a transient outage before the hold expires. */
      }
      if (active) timer = setTimeout(renew, delay);
    };
    void renew();
    return () => {
      active = false;
      clearTimeout(timer);
      void engine
        .once("approval.editing", { approval_id, editor, editing: false })
        .catch(() => undefined);
    };
  }, [approval_id, editing, online, engine]);
}
