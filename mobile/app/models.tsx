import { router, useLocalSearchParams } from "expo-router";
import { useQuery, useQueryClient, useIsFetching } from "@tanstack/react-query";
import {
  AudioLines,
  Brain,
  MessagesSquare,
  ChartNoAxesColumn,
  Image,
  Mic,
  Network,
  Video,
} from "lucide-react-native";
import { Card, Label, Page, Row, Section } from "../src/ui";
import { Media } from "../src/providers/media";
import { Load } from "../src/collections";
import { useAtlas } from "../src/runtime";
import { Decision } from "../src/providers/decision";
import { Language } from "../src/providers/language";
const sections = [
  {
    id: "language",
    name: "Language",
    icon: MessagesSquare,
    detail: "Main model, helpers and background work",
  },
  {
    id: "decision",
    name: "Decision",
    icon: Brain,
    detail: "Filter incoming events",
  },
  {
    id: "speech",
    name: "Speech",
    icon: Mic,
    detail: "Transcribe recordings and dictation",
  },
  {
    id: "audio",
    name: "Audio",
    icon: AudioLines,
    detail: "Generate voice, music and sound",
  },
  {
    id: "image",
    name: "Images",
    icon: Image,
    detail: "Generate and edit images",
  },
  { id: "video", name: "Video", icon: Video, detail: "Generate video clips" },
  {
    id: "embeddings",
    name: "Embeddings",
    icon: Network,
    detail: "Search your memory by meaning",
  },
  {
    id: "usage",
    name: "Usage",
    icon: ChartNoAxesColumn,
    detail: "Tokens, bills and estimates",
  },
] as const;
export default function Models() {
  const { section } = useLocalSearchParams<{ section?: string }>();
  const panel = sections.find((s) => s.id === section);
  const client = useQueryClient();
  const active = useIsFetching({ queryKey: ["model"] });
  return (
    <Page
      back
      title={panel?.name ?? "Models"}
      refreshing={active > 0}
      refresh={() => void client.invalidateQueries({ queryKey: ["model"] })}
    >
      {panel?.id === "language" ? (
        <Language />
      ) : panel?.id === "decision" ? (
        <Decision />
      ) : panel?.id === "usage" ? (
        <Usage />
      ) : panel ? (
        <Media section={panel.id} />
      ) : (
        <>
          <Section title="Model settings">
            <Card style={{ paddingVertical: 4 }}>
              {sections.map((s) => (
                <Row
                  key={s.id}
                  title={s.name}
                  detail={s.detail}
                  icon={s.icon}
                  onPress={() =>
                    router.push({
                      pathname: "/models",
                      params: { section: s.id },
                    })
                  }
                />
              ))}
            </Card>
          </Section>
          <Label size={14} tone="muted">
            Changes apply to this Atlas profile on all devices. API keys are
            saved on your Atlas server.
          </Label>
        </>
      )}
    </Page>
  );
}
function Usage() {
  const { engine, online } = useAtlas();
  const read = useQuery({
    queryKey: ["model", "usage"],
    enabled: online,
    queryFn: () => engine.request("cost.read", {}),
  });
  const v = read.data;
  if (!v) return <Load read={read} />;
  const dollars = (n: number) =>
    "$" +
    n.toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 4,
    });
  return (
    <>
      <Load read={read} />
      <Section title="Costs in USD">
        <Card>
          <Row title="Model charges" detail={dollars(v.model_billed_usd)} />
          <Row
            title="Paid tools · estimate"
            detail={dollars(v.paid_tools_estimated_usd)}
          />
          <Row
            title="Computer · estimate"
            detail={dollars(v.computer_estimated_usd)}
          />
          <Row
            title="Reserved or uncertain"
            detail={dollars(v.reserved_or_uncertain_usd)}
          />
          {v.storage_month_estimated_usd !== null && (
            <Row
              title="Monthly storage · estimate"
              detail={dollars(v.storage_month_estimated_usd)}
            />
          )}
          {v.server_month_estimated_usd !== null && (
            <Row
              title="Monthly server · estimate"
              detail={dollars(v.server_month_estimated_usd)}
            />
          )}
          {!v.pricing_configured && (
            <Label tone="muted" size={14}>
              Some pricing is missing. Estimates may be incomplete.
            </Label>
          )}
          {v.infrastructure_uncertain && (
            <Label tone="muted" size={14}>
              Infrastructure costs are still uncertain.
            </Label>
          )}
        </Card>
      </Section>
      <Section title="Tokens">
        <Card>
          {[
            ["Input", v.input_tokens],
            ["Cached", v.cached_tokens],
            ["Output", v.output_tokens],
            ["Reasoning", v.reasoning_tokens],
          ].map(([label, count]) => (
            <Row
              key={label}
              title={String(label)}
              detail={count?.toLocaleString() ?? "Unavailable"}
            />
          ))}
        </Card>
      </Section>
      {!!v.research_usage?.length && (
        <Section title="Research">
          {v.research_usage.map((r) => (
            <Card key={r.provider}>
              <Row
                title={r.provider}
                detail={
                  r.provider_units +
                  " units · " +
                  r.reserved_units +
                  " reserved · " +
                  dollars(r.estimated_usd)
                }
              />
            </Card>
          ))}
        </Section>
      )}
    </>
  );
}
