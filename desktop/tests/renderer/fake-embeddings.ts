// The fake engine's Settings › Models › Embeddings (embeddings.*): two local ONNX models (both
// missing initially so static fallback is active), and OpenAI cloud without a key.
import type {
  CloudEmbeddingModelView,
  EmbeddingActiveMode,
  EmbeddingKeyResult,
  EmbeddingsView,
  LocalEmbeddingModelView,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

const INVALID_PARAMS = -32602;
export const GOOD_EMBEDDING_KEY = "sk-valid-embedding-key";

const local = (
  id: string,
  name: string,
  summary: string,
  bytes: number,
  ram_mb: number,
  state: LocalEmbeddingModelView["state"],
): LocalEmbeddingModelView => ({
  id,
  name,
  summary,
  bytes,
  ram_mb,
  state,
  received: null,
  total: null,
});

export class FakeEmbeddings {
  chosen: string | null = null;
  readonly local: LocalEmbeddingModelView[] = [
    local(
      "bge-base-en-v1.5",
      "BGE Base (recommended)",
      "Best local accuracy · ~210 MB RAM · ~5 ms",
      110_314_845,
      210,
      "missing",
    ),
    local(
      "bge-small-en-v1.5",
      "BGE Small (lightweight)",
      "Smaller footprint · ~70 MB RAM · ~2 ms",
      34_245_934,
      70,
      "missing",
    ),
  ];
  readonly cloud: CloudEmbeddingModelView[] = [
    {
      id: "openai:text-embedding-3-small",
      name: "OpenAI text-embedding-3-small",
      provider: {
        id: "openai",
        name: "OpenAI",
        keys_at: "https://platform.openai.com/api-keys",
        key_from: null,
      },
      model: "text-embedding-3-small",
      models: ["text-embedding-3-small", "text-embedding-3-large"],
    },
  ];

  readonly handlers: Pick<
    FakeEngine["handlers"],
    | "embeddings.get"
    | "embeddings.choose"
    | "embeddings.download"
    | "embeddings.cancel"
    | "embeddings.delete"
    | "embeddings.save_key"
    | "embeddings.test_key"
    | "embeddings.remove_key"
  > = {
    "embeddings.get": (_params, { answer }) => answer(this.view()),
    "embeddings.choose": ({ model }, { answer, refuse }) => {
      if (model === "off") {
        this.chosen = "off";
        return answer(this.view());
      }
      const here = this.local.find((each) => each.id === model);
      const keyed = this.cloud.find((each) => each.id === model);
      if (here && here.state !== "installed")
        return refuse({ code: INVALID_PARAMS, message: `Download ${here.name} first.` });
      if (keyed && keyed.provider.key_from === null)
        return refuse({ code: INVALID_PARAMS, message: `Add your ${keyed.provider.name} key.` });
      if (!here && !keyed) return refuse({ code: INVALID_PARAMS, message: "No such model." });
      this.chosen = model;
      answer(this.view());
    },
    "embeddings.download": ({ model }, { answer }) => {
      const target = this.local.find((each) => each.id === model);
      this.at(model, { state: "downloading", received: 0, total: target?.bytes ?? 110_000_000 });
      answer(this.view());
    },
    "embeddings.cancel": ({ model }, { answer }) => {
      this.at(model, { state: "missing", received: null, total: null });
      answer(this.view());
    },
    "embeddings.delete": ({ model }, { answer, refuse }) => {
      if (model === this.chosen)
        return refuse({ code: INVALID_PARAMS, message: "Switch models before deleting." });
      this.at(model, { state: "missing", received: null, total: null });
      answer(this.view());
    },
    "embeddings.save_key": ({ provider, key, model }, { answer }) => {
      const target = this.cloud.find((each) => each.provider.id === provider);
      if (!target) {
        return answer({ works: false, said: "Unknown provider.", embeddings: this.view() });
      }
      const ok = key === undefined ? target.provider.key_from !== null : key === GOOD_EMBEDDING_KEY;
      if (ok) {
        if (key !== undefined) target.provider = { ...target.provider, key_from: "key_file" };
        if (model) {
          target.model = model;
          target.id = `${provider}:${model}`;
          this.chosen = target.id;
        }
      }
      const result: EmbeddingKeyResult = {
        works: ok,
        said: ok ? "Your OpenAI key works." : "OpenAI refused that key.",
        embeddings: this.view(),
      };
      answer(result);
    },
    "embeddings.test_key": ({ provider }, { answer }) => {
      const target = this.cloud.find((each) => each.provider.id === provider);
      const ok = target?.provider.key_from !== null;
      answer({
        works: ok,
        said: ok ? "Your OpenAI key works." : "No key saved.",
        embeddings: this.view(),
      });
    },
    "embeddings.remove_key": ({ provider }, { answer }) => {
      const target = this.cloud.find((each) => each.provider.id === provider);
      if (target) {
        target.provider = { ...target.provider, key_from: null };
        if (this.chosen?.startsWith(`${provider}:`)) this.chosen = "off";
      }
      answer(this.view());
    },
  };

  received(modelId: string, bytes: number) {
    const target = this.local.find((each) => each.id === modelId);
    if (!target) return;
    if (bytes >= target.bytes) {
      this.at(modelId, { state: "installed", received: null, total: null });
      if (this.chosen === null) this.chosen = modelId;
    } else {
      this.at(modelId, { state: "downloading", received: bytes, total: target.bytes });
    }
  }

  view(): EmbeddingsView {
    const mode: EmbeddingActiveMode =
      this.chosen && this.chosen !== "off"
        ? this.local.some((m) => m.id === this.chosen && m.state === "installed")
          ? "local"
          : this.cloud.some((m) => m.id === this.chosen && m.provider.key_from !== null)
            ? "cloud"
            : "static"
        : "static";
    return {
      chosen: this.chosen,
      active_mode: mode,
      local: this.local.map((m) => ({ ...m })),
      cloud: this.cloud.map((m) => ({
        ...m,
        provider: { ...m.provider },
        models: [...(m.models ?? [])],
      })),
    };
  }

  private at(id: string, patch: Partial<LocalEmbeddingModelView>) {
    const idx = this.local.findIndex((each) => each.id === id);
    const current = this.local[idx];
    if (current) this.local[idx] = { ...current, ...patch };
  }
}
