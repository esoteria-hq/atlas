import { useRef, useState } from "react";
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ChevronLeft, QrCode, Server, ShieldCheck } from "lucide-react-native";
import { CameraView, useCameraPermissions } from "expo-camera";
import { randomUUID } from "expo-crypto";
import { cloudLogin } from "./sign-in";
import {
  type Profile,
  type Invite,
  readInvite,
  exchange,
  verifyServer,
} from "./connection";
import { Lockup, Orb } from "./brand";
import { Button, Card, Field, Label, IconButton, Problem, Row } from "./ui";
import { useColors } from "./theme";

type Step =
  | { page: "welcome" | "connect" | "scan" }
  | { page: "confirm"; invite: Invite }
  | { page: "verify"; credentials: Awaited<ReturnType<typeof exchange>> };
export function Access({
  onConnect,
  cancel,
  message,
}: {
  onConnect: (profile: Profile) => void;
  cancel?: () => void;
  message?: string;
}) {
  const c = useColors();
  const [step, show] = useState<Step>({ page: "welcome" });
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState<unknown>(null);
  const [typed, type] = useState("");
  const lock = useRef(false);
  const [permission, request] = useCameraPermissions();
  function jump(next: Step) {
    setIssue(null);
    show(next);
  }
  function goBack() {
    type("");
    if (step.page === "welcome") cancel?.();
    else
      jump({
        page:
          step.page === "scan" || step.page === "confirm"
            ? "connect"
            : "welcome",
      });
  }
  async function attempt(action: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setIssue(null);
    try {
      await action();
    } catch (e) {
      setIssue(e);
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  async function verify(credentials: Awaited<ReturnType<typeof exchange>>) {
    jump({ page: "verify", credentials });
    const computer = await verifyServer(credentials);
    onConnect({
      ...credentials,
      id: randomUUID(),
      name: credentials.kind === "cloud" ? "Atlas Cloud" : computer,
    });
  }
  function review(text: string) {
    try {
      jump({ page: "confirm", invite: readInvite(text) });
      type("");
    } catch (e) {
      setIssue(e);
      show({ page: "connect" });
    }
  }
  const first = step.page === "welcome";
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: c.bg }}>
      <KeyboardAvoidingView
        style={{ flex: 1 }}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
      >
        <ScrollView
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={{
            paddingHorizontal: 24,
            paddingVertical: 16,
            flexGrow: 1,
            gap: 16,
          }}
        >
          <View
            style={{
              alignItems: "center",
              minHeight: 46,
              justifyContent: "center",
            }}
          >
            {(!first || cancel) && (
              <View style={{ position: "absolute", left: -12 }}>
                <IconButton
                  label="Back"
                  icon={ChevronLeft}
                  onPress={goBack}
                  disabled={busy}
                />
              </View>
            )}
            <Lockup width={84} />
          </View>
          {first && (
            <>
              <View
                style={{
                  alignItems: "center",
                  justifyContent: "center",
                  flex: 1,
                  paddingVertical: 44,
                  gap: 12,
                }}
              >
                <View style={{ marginBottom: 26 }}>
                  <Orb size={150} />
                </View>
                <Label size={29} strong>
                  Welcome to Atlas
                </Label>
                <Label style={{ textAlign: "center" }} tone="muted">
                  {message || "Open your Atlas on this iPhone."}
                </Label>
              </View>
              <Problem error={issue} />
              <Button
                title="Continue with Atlas Cloud"
                primary
                busy={busy}
                onPress={() =>
                  attempt(async () => {
                    const result = await cloudLogin();
                    if (result) await verify(result);
                  })
                }
              />
              <Button
                title="Connect your own Atlas"
                disabled={busy}
                onPress={() => jump({ page: "connect" })}
              />
            </>
          )}
          {step.page === "connect" && (
            <>
              <Label strong size={26}>
                Connect your Atlas
              </Label>
              <Label tone="secondary">
                On your computer, open Settings → Where Atlas runs → Connect a
                phone.
              </Label>
              <Button
                title="Scan QR code"
                primary
                icon={QrCode}
                busy={busy}
                onPress={() =>
                  attempt(async () => {
                    const access = permission?.granted
                      ? permission
                      : await request();
                    if (!access.granted)
                      throw new Error(
                        "Allow camera access in Settings or paste the code below.",
                      );
                    jump({ page: "scan" });
                  })
                }
              />
              <Label strong>Or paste a Connect code</Label>
              <Field
                accessibilityLabel="Connect code"
                value={typed}
                onChangeText={type}
                autoCapitalize="none"
                autoCorrect={false}
                secureTextEntry
                placeholder="Temporary Connect code"
                onSubmitEditing={() => review(typed)}
              />
              <Button
                title="Continue"
                disabled={!typed.trim()}
                onPress={() => review(typed)}
              />
              <Problem error={issue} />
              <Card>
                <Label strong>Running Atlas on a server?</Label>
                <Label tone="muted" size={14}>
                  Run this on the computer hosting Atlas. Replace the example
                  with the HTTPS address this phone can reach.
                </Label>
                <Label
                  selectable
                  size={14}
                  style={{
                    fontFamily: Platform.OS === "ios" ? "Menlo" : "monospace",
                  }}
                >
                  atlas connect --pair --address https://atlas.example.com
                </Label>
              </Card>
            </>
          )}
          {step.page === "scan" && (
            <>
              <Label strong size={26}>
                Scan your Atlas code
              </Label>
              <View
                style={{ aspectRatio: 1, overflow: "hidden", borderRadius: 24 }}
              >
                <CameraView
                  style={{ flex: 1 }}
                  facing="back"
                  barcodeScannerSettings={{ barcodeTypes: ["qr"] }}
                  onBarcodeScanned={(e) => review(e.data)}
                />
              </View>
              <Label tone="muted">
                Point the camera at the code on your computer.
              </Label>
              <Button title="Enter a code instead" onPress={goBack} />
            </>
          )}
          {step.page === "confirm" && (
            <>
              <View style={{ alignItems: "center", paddingVertical: 28 }}>
                <Orb size={96} />
              </View>
              <Label size={26} strong>
                Connect to this Atlas?
              </Label>
              <Card>
                <Row
                  icon={Server}
                  title={step.invite.serverUrl}
                  detail="Self-hosted Atlas"
                />
                <Row
                  icon={ShieldCheck}
                  title="Check the server address"
                  detail="Only connect if you recognize this server and requested the code yourself."
                />
              </Card>
              <Label tone="muted">
                Your chats, memory and connections stay on this server. You can
                remove this iPhone later.
              </Label>
              <View style={{ flex: 1 }} />
              <Problem error={issue} />
              <Button
                title="Connect"
                primary
                busy={busy}
                onPress={() =>
                  attempt(async () => verify(await exchange(step.invite)))
                }
              />
              <Button title="Cancel" disabled={busy} onPress={goBack} />
            </>
          )}
          {step.page === "verify" && (
            <View
              style={{
                flex: 1,
                justifyContent: "center",
                gap: 18,
                alignItems: "center",
              }}
            >
              <Orb size={110} state="verifying" />
              <Label size={23} strong>
                Checking your Atlas
              </Label>
              {busy ? (
                <ActivityIndicator color={c.ink} />
              ) : (
                <Problem
                  error={issue}
                  retry={() => attempt(() => verify(step.credentials))}
                />
              )}
            </View>
          )}
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}
