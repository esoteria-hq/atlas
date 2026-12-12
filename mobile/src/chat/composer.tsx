import type { SessionCreateParams } from "../../../desktop/src/contract/generated";
import { useCallback, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ActivityIndicator,
  Keyboard,
  Image,
  ScrollView,
  Platform,
  Pressable,
  TextInput,
  View,
} from "react-native";
import { router, useFocusEffect, useNavigation } from "expo-router";
import { File } from "expo-file-system";
import { CryptoDigestAlgorithm, digest } from "expo-crypto";
import type { DocumentPickerAsset } from "expo-document-picker";
import { chooseFiles, type Source } from "./picker";
import {
  ArrowUp,
  Paperclip,
  Plus,
  X,
  Camera,
  Images,
  FolderOpen,
} from "lucide-react-native";
import {
  filesRefusal,
  drawsPicture,
  sizeOf,
} from "../../../desktop/src/renderer/lib/extras-words";
import { useDictation } from "../settings/dictation";
import { Dictate } from "../audio";
import { useAtlas } from "../runtime";
import { useColors } from "../theme";
import { IconButton, Label, Problem, Row, Card } from "../ui";
import { submit, upload, type Owner } from "./send";

export function useFiles() {
  const { engine } = useAtlas();
  const [selected, set] = useState<DocumentPickerAsset[]>([]);
  const [progress, setProgress] = useState("");
  const [choosing, show] = useState(false);
  const pick = useMutation({
    mutationFn: async (source: Source) => {
      const assets = await chooseFiles(source, selected.length);
      if (!assets.length) return;
      const files = [...selected, ...assets];
      const reason = filesRefusal(
        files.map((asset) => ({
          name: asset.name,
          size: asset.size ?? new File(asset.uri).size,
          type: asset.mimeType ?? "",
        })),
      );
      if (reason) throw new Error(reason);
      set(files);
    },
  });
  const send = async (sessionId: string, owner?: Owner) => {
    const ids = [];
    try {
      for (const asset of selected) {
        const { name } = asset;
        setProgress("Adding " + name);
        const bytes = asset.file
          ? new Uint8Array(await asset.file.arrayBuffer())
          : await new File(asset.uri).bytes();
        const hash = await digest(CryptoDigestAlgorithm.SHA256, bytes);
        const sha256 = Array.from(new Uint8Array(hash), (n) =>
          n.toString(16).padStart(2, "0"),
        ).join("");
        const file = await upload(
          engine,
          sessionId,
          {
            name,
            media_type: asset.mimeType ?? "application/octet-stream",
            bytes,
            sha256,
          },
          (n) => setProgress(name + " · " + n + "%"),
          owner,
        );
        ids.push(file.id);
      }
      return ids;
    } finally {
      setProgress("");
    }
  };
  const choose = (source: Source) => () => {
    show(false);
    pick.mutate(source);
  };
  const chips = (busy: boolean) => (
    <>
      <Problem error={pick.error} />
      {choosing && !busy && (
        <Card style={{ paddingVertical: 4, gap: 0 }}>
          <View
            style={{
              flexDirection: "row",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <Label strong>Add an attachment</Label>
            <IconButton
              variant="secondary"
              icon={X}
              label="Close attachment menu"
              onPress={() => show(false)}
            />
          </View>
          <Row icon={Images} title="Choose photos" onPress={choose("photos")} />
          <Row icon={Camera} title="Take a photo" onPress={choose("camera")} />
          <Row
            icon={FolderOpen}
            title="Browse files"
            onPress={choose("files")}
          />
        </Card>
      )}
      {!!selected.length && (
        <ScrollView
          keyboardShouldPersistTaps="handled"
          style={{ maxHeight: 132 }}
        >
          {selected.map((asset, i) => (
            <View
              key={i}
              style={{ flexDirection: "row", alignItems: "center", gap: 6 }}
            >
              {asset.mimeType && drawsPicture(asset.mimeType) && (
                <Image
                  source={{ uri: asset.uri }}
                  style={{ width: 36, height: 36, borderRadius: 6 }}
                  accessibilityLabel="Selected image"
                />
              )}
              <Label size={14} numberOfLines={1} style={{ flex: 1 }}>
                {asset.name}
              </Label>
              {!!asset.size && (
                <Label size={13} tone="muted">
                  {sizeOf(asset.size)}
                </Label>
              )}
              <IconButton
                variant="secondary"
                icon={X}
                disabled={busy}
                label={"Remove " + asset.name}
                onPress={() => set(selected.filter((_, index) => index !== i))}
              />
            </View>
          ))}
        </ScrollView>
      )}
      {!!progress && (
        <Label tone="muted" size={14} accessibilityLiveRegion="polite">
          {progress}
        </Label>
      )}
    </>
  );
  return {
    send,
    selected,
    chips,
    pick: () => {
      Keyboard.dismiss();
      pick.reset();
      show(!choosing);
    },
    picking: pick.isPending,
    clear: () => {
      set([]);
      show(false);
      pick.reset();
    },
  };
}

type Props = {
  sessionId?: string;
  newPage?: boolean;
  disabled?: boolean;
  onSent?: () => void;
  initialText?: string;
  area?: SessionCreateParams["area"];
  starter?: string;
};
export function Composer({
  sessionId,
  newPage,
  disabled,
  onSent,
  initialText,
  area,
  starter,
}: Props) {
  const c = useColors();
  const { engine, cache, online } = useAtlas();
  const queries = useQueryClient();
  const navigation = useNavigation();
  const draftKey =
    "chat.draft." +
    (sessionId ?? (area ? area + "." + (starter ?? "new") : "new"));
  const [text, set] = useState(
    () =>
      (starter ? cache.get(draftKey) : null) ??
      initialText ??
      cache.get(draftKey) ??
      "",
  );
  const files = useFiles();
  const { visible } = useDictation();
  const change = (next: string) => {
    set(next);
    cache.set(draftKey, next || null);
  };
  useFocusEffect(
    useCallback(() => {
      if (initialText === undefined) set(cache.get(draftKey) ?? "");
    }, [cache, draftKey, initialText]),
  );
  const send = useMutation({
    mutationFn: async () => {
      Keyboard.dismiss();
      const id = await submit(
        engine,
        sessionId,
        text.trim(),
        files.selected.map((f) => f.uri),
        files.send,
        undefined,
        area ? { area, starter } : undefined,
      );
      change("");
      files.clear();
      void queries.invalidateQueries({ queryKey: ["chats"] });
      if (!navigation.isFocused()) return;
      onSent?.();
      if (!sessionId) {
        const href = { pathname: "/chat" as const, params: { id } };
        if (newPage) router.replace(href);
        else router.push(href);
      }
    },
  });
  const busy = send.isPending || files.picking;
  const ready = !!text.trim() || !!files.selected.length;
  const canSend = online && !disabled && !busy;
  return (
    <View style={{ gap: 4 }}>
      <Problem error={send.error} />
      {files.chips(busy)}
      <View
        style={{
          borderRadius: 22,
          borderWidth: 1,
          borderColor: c.line,
          backgroundColor: c.surface,
          flexDirection: "row",
          alignItems: "flex-end",
          padding: 4,
        }}
      >
        <IconButton
          label="Attach a file"
          icon={files.selected.length ? Paperclip : Plus}
          disabled={busy}
          onPress={files.pick}
        />
        <TextInput
          value={text}
          onChangeText={change}
          editable={!busy}
          multiline
          numberOfLines={
            Platform.OS === "web"
              ? Math.min(4, text.split("\n").length)
              : undefined
          }
          scrollEnabled
          style={{
            flex: 1,
            maxHeight: 120,
            minHeight: 44,
            paddingVertical: 11,
            paddingHorizontal: 3,
            fontFamily: "AtlasRegular",
            fontSize: 16,
            lineHeight: 22,
            color: c.ink,
          }}
          accessibilityLabel="Message Atlas"
          placeholder={visible ? "Talk to Atlas, or type" : "Message Atlas"}
          placeholderTextColor={c.muted}
        />
        {ready ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Send"
            disabled={!canSend}
            style={{
              width: 44,
              height: 44,
              backgroundColor: c.ink,
              borderRadius: 24,
              opacity: canSend || busy ? 1 : 0.45,
              alignItems: "center",
              justifyContent: "center",
            }}
            onPress={() => send.mutate()}
          >
            {busy ? (
              <ActivityIndicator color={c.bg} />
            ) : (
              <ArrowUp color={c.bg} size={20} />
            )}
          </Pressable>
        ) : visible ? (
          <Dictate onText={change} />
        ) : null}
      </View>
    </View>
  );
}
