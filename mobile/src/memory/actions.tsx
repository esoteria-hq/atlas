import { useRef, useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { useQueryClient } from "@tanstack/react-query";
import { Undo2 } from "lucide-react-native";
import { Button, Card, Field, Label, Problem } from "../ui";
import { useAtlas } from "../runtime";
import {
  type Item,
  type Change,
  type Result,
  change,
  keys,
  places,
  titles,
  canForget,
} from "./model";

export type Panel =
  | Extract<Change, { type: "add" | "edit" | "remove" | "forget" }>
  | { type: "unmark"; id: number; topic: string };
export function useChanges(onForget: () => void) {
  const atlas = useAtlas();
  const client = useQueryClient();
  const active = useRef(false);
  const [busy, wait] = useState(false);
  const [problem, fail] = useState<unknown>();
  const [panel, set] = useState<Panel>();
  const [result, show] = useState<Result>();
  const open = (next?: Panel) => {
    fail(undefined);
    set(next);
  };
  async function run(action: Change) {
    if (!atlas.online || active.current) return;
    active.current = true;
    wait(true);
    fail(undefined);
    try {
      const reply = await change(atlas.engine, action);
      show(reply);
      set(undefined);
    } catch (error) {
      fail(error);
    } finally {
      try {
        if (action.type === "forget") {
          onForget();
          atlas.cache.set("pages.v1", null);
          await client.cancelQueries();
          client.removeQueries({ type: "inactive" });
          await client.resetQueries();
        } else await client.invalidateQueries({ queryKey: ["memory"] });
      } finally {
        active.current = false;
        wait(false);
      }
    }
  }
  return {
    open,
    run,
    busy,
    disabled: busy || !atlas.online,
    panel,
    result,
    problem,
    clear: () => show(undefined),
  };
}
export type Changes = ReturnType<typeof useChanges>;

export function Feedback({ actions }: { actions: Changes }) {
  const { result, problem, run, disabled, clear } = actions;
  return (
    <>
      <Problem error={problem} />
      {result && (
        <Card>
          <Label
            accessibilityLiveRegion="polite"
            tone={result.partial ? "error" : "secondary"}
            size={15}
          >
            {result.message}
          </Label>
          {result.undo && (
            <Button
              title="Undo"
              icon={Undo2}
              disabled={disabled}
              onPress={() => void run({ type: "restore", undo: result.undo! })}
            />
          )}
          {!result.undo && <Button title="Done" onPress={clear} />}
        </Card>
      )}
    </>
  );
}

export function Editor({
  action,
  actions,
}: {
  action: Panel;
  actions: Changes;
}) {
  const { open, run, disabled, busy, problem } = actions;
  const writing = action.type === "add" || action.type === "edit";
  const selling =
    action.type === "edit" && action.item.target.kind === "selling";
  const question = action.type === "add" && action.text.trim().endsWith("?");
  const title = {
    add: question ? "Ask Atlas" : "Remember",
    edit: selling && !actionText(action) ? "Clear answer" : "Save changes",
    forget: "Forget everywhere",
    remove: "Remove",
    unmark: "Remove marker",
  }[action.type];
  const allowed = !writing || selling || action.text.trim().length > 0;
  return (
    <>
      {action.type === "add" && (
        <>
          <Label strong>Save under</Label>
          <View style={{ gap: 7, flexDirection: "row", flexWrap: "wrap" }}>
            {keys.map((file) => (
              <Button
                key={file}
                title={titles[places[file]]}
                primary={action.file === file}
                disabled={busy}
                onPress={() => open({ ...action, file })}
              />
            ))}
          </View>
        </>
      )}
      {writing ? (
        <>
          <Label strong>
            {action.type === "add"
              ? "What should Atlas remember?"
              : "Saved words"}
          </Label>
          <Field
            accessibilityLabel="Memory text"
            multiline
            autoFocus
            editable={!busy}
            value={action.text}
            onChangeText={(text) => open({ ...action, text })}
            maxLength={selling ? 600 : undefined}
            style={{ minHeight: 126, textAlignVertical: "top" }}
          />
          {question && (
            <Label size={15}>
              This opens your question in a new chat for review.
            </Label>
          )}
        </>
      ) : (
        <Card>
          <Label selectable>
            {action.type === "unmark" ? action.topic : action.item.shown}
          </Label>
        </Card>
      )}
      {action.type === "forget" && (
        <Label>
          Atlas will erase these words from memory, history and the Rolodex. It
          keeps a short topic marker to prevent learning them again. You can’t
          undo this.
        </Label>
      )}
      {action.type === "unmark" && (
        <Label>
          Removing the marker lets Atlas learn this topic again. It won’t
          restore the forgotten words.
        </Label>
      )}
      {action.type === "remove" && (
        <Label>
          Remove this line from memory? Atlas keeps a copy in its history for
          Undo.
        </Label>
      )}
      <Problem error={problem} />
      <Button
        title={title}
        busy={busy}
        disabled={disabled || !allowed}
        primary={writing}
        destructive={!writing}
        onPress={() => {
          if (question && action.type === "add")
            router.push({
              pathname: "/chat",
              params: { text: action.text.trim() },
            });
          else void run(action);
        }}
      />
      <Button title="Cancel" disabled={busy} onPress={() => open()} />
    </>
  );
}
function actionText(action: Panel) {
  return "text" in action ? action.text.trim() : "";
}

export function MemoryCard({
  item,
  actions,
  label,
}: {
  item: Item;
  actions: Changes;
  label?: string;
}) {
  const { disabled, open, run } = actions;
  const { target } = item;
  const removable = target.kind === "point" || target.kind === "file";
  const editable =
    target.kind === "file" ||
    target.kind === "selling" ||
    (target.kind === "point" && target.point.kind !== "brief_meetings");
  return (
    <Card>
      {!!label && (
        <Label size={14} tone="muted">
          {label}
        </Label>
      )}
      {!!item.shown && <Label selectable>{item.shown}</Label>}
      {!!item.detail && (
        <Label size={14} tone="muted">
          {item.detail}
        </Label>
      )}
      <View style={{ flexDirection: "row", gap: 7, flexWrap: "wrap" }}>
        {editable && (
          <Button
            title={item.shown ? "Edit" : "Add answer"}
            disabled={disabled}
            onPress={() => open({ type: "edit", item, text: item.initial })}
          />
        )}
        {removable && (
          <Button
            title="Remove"
            disabled={disabled}
            onPress={() => open({ type: "remove", item })}
          />
        )}
        {target.kind === "archive" && (
          <Button
            title="Restore"
            primary
            disabled={disabled}
            onPress={() => void run({ type: "restore", undo: target.undo })}
          />
        )}
        {canForget(item) && (
          <Button
            title="Forget"
            disabled={disabled}
            destructive
            onPress={() => open({ type: "forget", item })}
          />
        )}
      </View>
    </Card>
  );
}
