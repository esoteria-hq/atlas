import { useEffect, useRef, useState } from "react";
import {
  AppState,
  Image,
  PixelRatio,
  View,
  type GestureResponderEvent,
} from "react-native";
import { fromByteArray } from "base64-js";
import {
  ArrowLeft,
  ArrowRight,
  CornerDownLeft,
  Delete,
  Keyboard,
  RotateCw,
  Send,
  StepForward,
} from "lucide-react-native";
import {
  decode,
  encode,
  MAX_TEXT,
  type FromViewer,
  type ToViewer,
} from "../../../desktop/src/renderer/app/screen/page-frames";
import { useAtlas } from "../runtime";
import { useColors } from "../theme";
import { Button, Field, IconButton, Label } from "../ui";
import {
  origin,
  keyPress,
  tap,
  viewport,
  type Target,
  type Size,
  type Shown,
} from "./model";

type Frame = Extract<ToViewer, { type: "frame" | "crisp_frame" }>;
type PageInfo = Extract<ToViewer, { type: "page" }>;
type SendInput = (...messages: FromViewer[]) => boolean;
type Point = { x: number; y: number };

function Controls({ send, page }: { send: SendInput; page?: PageInfo }) {
  const [typing, set] = useState(false);
  const [text, change] = useState("");
  const insert = () => {
    if (text && send({ type: "text", text })) change("");
  };
  return (
    <View style={{ gap: 6 }}>
      {typing && (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
          <Field
            autoFocus
            secureTextEntry
            autoCorrect={false}
            autoComplete="off"
            autoCapitalize="none"
            maxLength={MAX_TEXT}
            placeholder="Text for selected field"
            accessibilityLabel="Text for selected field"
            value={text}
            onChangeText={change}
            returnKeyType="send"
            onSubmitEditing={insert}
            style={{ flex: 1 }}
          />
          <IconButton
            label="Insert text"
            disabled={!text}
            icon={Send}
            onPress={insert}
          />
        </View>
      )}
      <View
        style={{
          flexDirection: "row",
          justifyContent: "space-between",
          flexWrap: "wrap",
        }}
      >
        <IconButton
          label="Previous page"
          icon={ArrowLeft}
          disabled={!page?.back}
          onPress={() => send({ type: "nav", action: "back", url: "" })}
        />
        <IconButton
          label="Next page"
          icon={ArrowRight}
          disabled={!page?.forward}
          onPress={() => send({ type: "nav", action: "forward", url: "" })}
        />
        <IconButton
          label="Reload page"
          icon={RotateCw}
          onPress={() => send({ type: "nav", action: "reload", url: "" })}
        />
        <IconButton
          label="Tab"
          icon={StepForward}
          onPress={() => send(...keyPress("Tab"))}
        />
        <IconButton
          label={typing ? "Hide keyboard" : "Type on page"}
          icon={Keyboard}
          onPress={() => {
            change("");
            set(!typing);
          }}
        />
        <IconButton
          label="Backspace"
          icon={Delete}
          onPress={() => send(...keyPress("Backspace"))}
        />
        <IconButton
          label="Enter"
          icon={CornerDownLeft}
          onPress={() => send(...keyPress("Enter"))}
        />
      </View>
    </View>
  );
}

function sendFrame(socket: WebSocket, message: FromViewer) {
  if (socket.readyState !== WebSocket.OPEN) return false;
  try {
    socket.send(encode(message).buffer);
    return true;
  } catch {
    return false;
  }
}

export function Browser({
  target,
  control,
}: {
  target: Target;
  control: boolean;
}) {
  const { engine } = useAtlas();
  const c = useColors();
  const [size, resize] = useState<Size>({ width: 0, height: 0 });
  const [problem, tell] = useState("");
  const [page, update] = useState<PageInfo>();
  const [closed, setClosed] = useState(false);
  const [retry, again] = useState(0);
  const [image, paint] = useState<{ seq: number; uri: string }>();
  const [shown, show] = useState<Shown>();
  const socket = useRef<WebSocket | null>(null);
  const gesture = useRef<Point | null>(null);
  const { session_id, task_id } = target;
  const sizeRef = useRef(size);
  const latest = useRef<Frame | null>(null);
  const painting = useRef(false);
  const painted = useRef<string | undefined>(undefined);
  function draw() {
    const next = latest.current;
    if (!next || painting.current) return;
    latest.current = null;
    painting.current = true;
    const jpeg = next.type === "frame";
    const uri =
      "data:image/" +
      (jpeg ? "jpeg" : "png") +
      ";base64," +
      fromByteArray(jpeg ? next.jpeg : next.png);
    if (painted.current === uri) {
      painting.current = false;
      show((current) => (current ? { ...current, seq: next.seq } : undefined));
      return;
    }
    paint({ seq: next.seq, uri });
  }
  useEffect(() => {
    sizeRef.current = size;
    if (size.width && size.height && socket.current)
      sendFrame(socket.current, viewport(size, PixelRatio.get()));
  }, [size]);
  useEffect(() => {
    let active = true;
    const reset = () => {
      painting.current = false;
      latest.current = null;
      painted.current = undefined;
      paint(undefined);
      show(undefined);
      update(undefined);
    };
    reset();
    tell("");
    setClosed(false);
    const fail = () => {
      if (!active) return;
      active = false;
      socket.current?.close();
      socket.current = null;
      reset();
      tell(
        "The live page disconnected. Reconnect to see what’s on the screen.",
      );
    };
    const connect = async () => {
      const { ticket } = await engine.request("screen.open", {
        session_id,
        task_id,
        wake: false,
      });
      if (!active) return;
      const address = await engine.screenSocket(ticket);
      if (!active) return;
      if (!address) return fail();
      const ws = new WebSocket(address.url, address.protocols);
      socket.current = ws;
      ws.binaryType = "arraybuffer";
      ws.onopen = () => {
        if (active && sizeRef.current.width)
          sendFrame(ws, viewport(sizeRef.current, PixelRatio.get()));
      };
      ws.onclose = fail;
      ws.onerror = fail;
      ws.onmessage = (e) => {
        if (!active) return;
        try {
          const message = decode(e.data);
          switch (message?.type) {
            case "frame":
            case "crisp_frame":
              setClosed(false);
              latest.current = message;
              draw();
              break;
            case "status":
              setClosed(message.chrome === "closed");
              if (message.chrome === "closed") reset();
              break;
            case "page":
              update(message);
              break;
          }
        } catch {
          fail();
        }
      };
    };
    void connect().catch(fail);
    return () => {
      active = false;
      socket.current?.close();
      socket.current = null;
      latest.current = null;
    };
  }, [engine, session_id, task_id, retry]);
  const enabled = control && !!shown && !problem && !closed;
  const send: SendInput = (...messages) => {
    const ws = socket.current;
    if (
      !enabled ||
      !ws ||
      AppState.currentState !== "active" ||
      engine.state !== "open"
    )
      return false;
    return messages.every((msg) => sendFrame(ws, msg));
  };
  function release(event: GestureResponderEvent) {
    const start = gesture.current;
    gesture.current = null;
    if (!start || !enabled || !shown) return;
    const { locationX, locationY } = event.nativeEvent;
    const dy = start.y - locationY;
    if (Math.abs(dy) < 8 && Math.abs(start.x - locationX) > 8) return;
    send(...tap(size, shown, start.x, start.y, Math.abs(dy) > 8 ? dy : 0));
  }
  return (
    <View style={{ flex: 1, gap: 6 }}>
      {!!page?.url && !!origin(page.url) && (
        <Label size={13} tone="muted" numberOfLines={1}>
          {origin(page.url)}
        </Label>
      )}
      {!!page?.title && (
        <Label size={15} numberOfLines={1} strong>
          {page.title}
        </Label>
      )}
      <View
        style={{
          flex: 1,
          minHeight: 125,
          borderWidth: 1,
          borderRadius: 16,
          overflow: "hidden",
          borderColor: c.line,
          backgroundColor: c.fill,
          justifyContent: "center",
          padding: image ? 0 : 16,
          gap: 12,
        }}
        onLayout={(e) => {
          const { width, height } = e.nativeEvent.layout;
          resize({ width, height });
        }}
        accessibilityLabel="Atlas browser page"
        onStartShouldSetResponder={() => enabled}
        onResponderGrant={(e) => {
          gesture.current = {
            x: e.nativeEvent.locationX,
            y: e.nativeEvent.locationY,
          };
        }}
        onResponderRelease={release}
        onResponderTerminate={() => {
          gesture.current = null;
        }}
      >
        {image ? (
          <Image
            source={{ uri: image.uri }}
            resizeMode="contain"
            accessible={false}
            pointerEvents="none"
            style={{ width: "100%", height: "100%" }}
            onLoad={(event) => {
              const current = socket.current;
              const loaded = (width: number, height: number) => {
                if (current !== socket.current) return;
                painted.current = image.uri;
                show({ seq: image.seq, width, height });
                painting.current = false;
                draw();
              };
              const dimensions = event.nativeEvent.source;
              if (dimensions) loaded(dimensions.width, dimensions.height);
              else Image.getSize(image.uri, loaded, () => current?.close());
            }}
            onError={() => {
              socket.current?.close();
            }}
          />
        ) : (
          <>
            <Label tone="secondary" style={{ textAlign: "center" }}>
              {problem ||
                (closed
                  ? "Atlas’s browser is closed. It opens again when Atlas browses."
                  : "Waiting for the live page…")}
            </Label>
            {!!problem && (
              <Button
                title="Reconnect page"
                onPress={() => again((n) => n + 1)}
              />
            )}
          </>
        )}
      </View>
      {enabled && <Controls key={page?.url} send={send} page={page} />}
    </View>
  );
}
