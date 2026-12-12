import {
  actions,
  btn,
  detail,
  field,
  I,
  info,
  intro,
  label,
  list,
  pill,
  provider,
  row,
  section,
  success,
  tabs,
} from "./parts";

const effort = (
  <>
    {label("Reasoning effort")}
    {tabs(["High"], ["Low"], ["Medium"], ["Max"])}
  </>
);
const save = (back: string) => actions(btn("Cancel", back), btn("Save", back, true));
const masked = (name = "API key") => field(name, "••••••••••••");
const server = (model: string) => (
  <>
    {field("Server address", "http://localhost:11434/v1")}
    {field("Model ID", model)}
    {field("Server key · Optional", "")}
    <div className="note">
      The address is relative to the computer running Atlas. Leave the key blank for Ollama.
    </div>
  </>
);
section("AI configuration");
detail(
  "cfg-overview",
  "Model overview",
  "settings",
  <>
    {label("Capabilities")}
    {list(
      row("chat", "Language and chat", "DeepSeek Flash", "cfg-models"),
      row("wave", "Audio and speech", "Transcription ready", "cfg-audio"),
      row("grid", "Image generation", "Set up for Chat and Make", "cfg-image"),
      row("play", "Video", "Native or frames with speech", "cfg-video"),
      row("bolt", "Decision", "Using the language model", "cfg-decision"),
      row("layers", "Embeddings", "Built-in skill list", "cfg-embeddings"),
    )}
    {label("More")}
    {list(
      row("people", "Subagents", "Same as chat", "cfg-subagents"),
      row("clock", "Background tasks", "Same as chat", "cfg-background"),
    )}
  </>,
);
detail(
  "cfg-apis",
  "API providers",
  "cfg-models",
  <>
    {label("Language and chat")}
    {list(
      row("bolt", "DeepSeek", "Active · Flash", "cfg-key"),
      row(provider("chatgpt"), "OpenAI", "Key refused", "cfg-refused"),
      row(provider("claude"), "Anthropic", "Needs key", "cfg-key-add"),
      row(provider("gemini"), "Google Gemini", "Connected · Inactive", "cfg-gemini"),
    )}
    {label("Local")}
    {row("computer", "Local server", "Ollama, LM Studio, llama.cpp or vLLM", "cfg-local")}
    {label("Included")}
    {row("spark", "Atlas’s AI", "Included in your Atlas Cloud plan", "cfg-overview")}
  </>,
);
detail(
  "cfg-local",
  "Local server",
  "cfg-apis",
  <>
    {intro("Use your computer", "Check that the server is running on Hannah’s MacBook.")}
    {server("qwen3")}
    {effort}
  </>,
  actions(btn("Cancel", "cfg-apis"), btn("Connect", "cfg-models", true)),
);

section("AI subscriptions");
detail(
  "cfg-claude",
  "Claude",
  "ai",
  <>
    {row(provider("claude"), "Claude", "Through Claude Code")}
    {intro(
      "Connect your plan",
      "On the computer running Atlas, sign in with Claude Code. For a remote server, run claude setup-token there.",
    )}
    {field("Sign-in token · Optional", "")}
    {row("bolt", "Default model", "Claude", "cfg-custom")}
    {effort}
  </>,
  actions(btn("Cancel", "ai"), btn("Check again", "welcome", true)),
);
detail(
  "cfg-chatgpt",
  "ChatGPT",
  "ai",
  <>
    {row(provider("chatgpt"), "ChatGPT", "Through Codex")}
    {intro(
      "Finish in the browser",
      "On the computer running Atlas, open the sign-in page shown by Codex and enter its code.",
    )}
    {list(
      row("globe", "Waiting for sign-in", "Return here when you’re done."),
      row("bolt", "Default model", "ChatGPT", "cfg-custom"),
    )}
    {effort}
  </>,
  actions(btn("Cancel", "ai"), btn("Check again", "welcome", true)),
);
detail(
  "cfg-custom",
  "Choose model",
  "cfg-models",
  <>
    {intro("Use a custom model", "Enter a model ID available on your plan.")}
    {field("Custom model ID", "")}
    {effort}
    {label("Or choose the default")}
    {row("reload", "Use the plan default", null, "cfg-models")}
  </>,
  save("cfg-models"),
);

section("Language keys");
detail(
  "cfg-key",
  "DeepSeek",
  "cfg-apis",
  <>
    {pill("Active", "check")}
    {field("Model", "DeepSeek Flash")}
    {masked("Saved key · Paste to replace")}
    {effort}
    {label("Activity")}
    {list(
      row("scale", "Usage", "Recorded tokens", "cfg-usage"),
      row("trash", "Remove key", null, "cfg-forget-key"),
    )}
  </>,
  save("cfg-apis"),
);
detail(
  "cfg-key-add",
  "Your own key",
  "ai",
  <>
    {label("Provider")}
    {row(provider("claude"), "Anthropic", "Change provider", "cfg-apis")}
    {field("Model", "Default model")}
    {field("API key", "")}
    {effort}
    <div className="note">Atlas checks your key before using it.</div>
  </>,
  actions(btn("Cancel", "ai"), btn("Connect", "welcome", true)),
);
detail(
  "cfg-refused",
  "OpenAI",
  "cfg-apis",
  <>
    {pill("Key refused", "alert", true)}
    {intro(
      "Check your key",
      "OpenAI didn’t accept this key. Check that it’s active and has access to the selected model.",
    )}
    {field("Replacement API key", "")}
    {row("bolt", "Choose another model", null, "cfg-custom")}
  </>,
  actions(btn("Cancel", "cfg-apis"), btn("Try again", "cfg-apis", true)),
);

section("Provider controls");
detail(
  "cfg-gemini",
  "Google Gemini",
  "cfg-apis",
  <>
    {row(provider("gemini"), "Google Gemini", "Connected · Inactive")}
    {field("Model", "gemini-2.5-flash")}
    {masked("Saved key · Paste to replace")}
    {effort}
  </>,
  actions(btn("Cancel", "cfg-apis"), btn("Use model", "cfg-models", true)),
);
detail(
  "cfg-forget-key",
  "Remove key",
  "cfg-key",
  <>
    {success(
      "key",
      "Remove the DeepSeek key?",
      "Atlas will need another provider to continue working. This won’t revoke the key at DeepSeek.",
    )}
    {list(row("bolt", "Choose a replacement", "API providers and local", "cfg-apis"))}
  </>,
  actions(btn("Keep key", "cfg-key"), btn("Remove", "cfg-apis", true)),
);
detail(
  "cfg-usage",
  "Usage",
  "cfg-models",
  <>
    {intro("Recorded tokens", "Requests made with your connected providers.")}
    {label("DeepSeek Flash")}
    <div className="card">
      {info(["Input", "48,120 tokens"], ["Output", "6,410 tokens"], ["Total", "54,530 tokens"])}
    </div>
    {label("Local server")}
    {row("computer", "No recorded tokens", "Usage appears after the first request.", "cfg-local")}
    {label("Limits")}
    {row("shield", "Rolling spend caps", null, "safety")}
  </>,
);

section("Speech and listening");
detail(
  "cfg-audio",
  "Audio",
  "cfg-overview",
  <>
    {intro("Speech", "Meetings, dictation and listening.")}
    {label("Hannah’s MacBook")}
    {list(
      row("wave", "Parakeet v3", "Ready · Active", "cfg-download"),
      row("download", "Parakeet v2", "Download on Mac", "cfg-download"),
    )}
    {label("Cloud transcription")}
    {list(
      row("globe", "OpenAI", "Connect", "cfg-speech-key"),
      row("wave", "Groq", "Connect", "cfg-groq"),
    )}
    {label("Audio understanding")}
    {list(
      row(provider("gemini"), "Google Gemini", "Music, tone and other sounds", "cfg-listen-key"),
      row("computer", "Local audio server", null, "cfg-listen-local"),
    )}
  </>,
);
detail(
  "cfg-download",
  "Speech on Mac",
  "cfg-audio",
  <>
    {pill("Downloading", "download")}
    {intro("Parakeet v2", "Keep Hannah’s MacBook online while Atlas downloads the speech model.")}
    {list(
      row("reload", "Speech model", "62% downloaded"),
      row("check", "Voice detector", "Ready"),
      row("check", "Speaker labels", "Ready"),
    )}
    {label("Current model")}
    {row("wave", "Parakeet v3", "In use until you switch")}
  </>,
  actions(btn("Back to audio", "cfg-audio", true)),
);
detail(
  "cfg-listen-local",
  "Audio server",
  "cfg-audio",
  <>
    {intro("Listen locally", "Choose a model that understands sound.")}
    {server("qwen2-audio")}
  </>,
  actions(btn("Cancel", "cfg-audio"), btn("Connect", "cfg-audio", true)),
);

section("Images and video");
detail(
  "cfg-image",
  "Image",
  "cfg-overview",
  <>
    {intro("Create pictures", "Choose a provider for Chat and Make.")}
    {label("Providers")}
    {list(
      row("grid", "OpenAI", "Connected · Inactive", "cfg-image-key"),
      row(provider("gemini"), "Google Gemini", "Connect", "cfg-image-gemini"),
      row("spark", "xAI", "Connect", "cfg-image-xai"),
    )}
  </>,
);
detail(
  "cfg-video",
  "Video",
  "cfg-overview",
  <>
    {intro(
      "Watch video",
      "Use a model that watches video directly or reads frames with a transcript.",
    )}
    {label("Cloud providers")}
    {list(
      row(provider("gemini"), "Google Gemini", "Native video", "cfg-video-key"),
      row("grid", "OpenAI", "Frames and speech", "cfg-video-openai"),
    )}
    {label("Hannah’s MacBook")}
    {row("computer", "Local video server", "Offline frames and speech", "cfg-video-local")}
  </>,
);
detail(
  "cfg-video-local",
  "Video server",
  "cfg-video",
  <>
    {intro("Watch locally", "Use a vision model for frames and a speech model for audio.")}
    {server("qwen2.5-vl")}
    {row("wave", "Speech transcription", "Parakeet v3", "cfg-audio")}
  </>,
  actions(btn("Disconnect", "cfg-video"), btn("Save", "cfg-video", true)),
);

section("Decisions and skills");
detail(
  "cfg-decision",
  "Decision",
  "cfg-overview",
  <>
    {intro("Filter events", "Choose what decides which events reach Atlas.")}
    {label("Default behavior")}
    {list(
      row("chat", "Use language model", "DeepSeek Flash", null, <I n="check" />),
      row("minus", "None", "Send events directly", "cfg-hooks"),
    )}
    {label("Dedicated provider")}
    {list(
      row(provider("gemini"), "Google Gemini", "Reuse your language key", "cfg-decision-key"),
      row("computer", "Local server", "Use a dedicated model", "cfg-decision-local"),
    )}
  </>,
);
detail(
  "cfg-decision-local",
  "Local decisions",
  "cfg-decision",
  <>
    {intro(
      "Filter on your computer",
      "Connect to a local model on the computer running Atlas or its network.",
    )}
    {server("qwen3")}
  </>,
  save("cfg-decision"),
);
detail(
  "cfg-embeddings",
  "Embeddings",
  "cfg-overview",
  <>
    {intro("Find relevant skills", "Choose a model to match your request to skills.")}
    {list(row("list", "Built-in skill list", "Default fallback", null, <I n="check" />))}
    {label("Hannah’s MacBook")}
    {list(
      row("download", "BGE Base", "Recommended", "cfg-bge"),
      row("layers", "BGE Small", "Lightweight · Ready", "cfg-bge-small"),
    )}
    {label("Cloud")}
    {row("globe", "OpenAI", "Connect", "cfg-embedding-key")}
  </>,
);

function configure(
  id: string,
  back: string,
  name: string,
  use: string,
  model: string,
  keyLabel = "API key",
) {
  detail(
    id,
    name,
    back,
    <>
      {label(use)}
      {row("bolt", name, model)}
      {field("Model ID", model)}
      {masked(keyLabel)}
      <div className="note">Enter a custom model ID to override the default for this provider.</div>
    </>,
    actions(btn("Cancel", back), btn("Save", back, true)),
  );
}
section("Audio providers");
configure("cfg-speech-key", "cfg-audio", "OpenAI", "Speech transcription", "gpt-4o-transcribe");
configure("cfg-groq", "cfg-audio", "Groq", "Speech transcription", "whisper-large-v3-turbo");
configure(
  "cfg-listen-key",
  "cfg-audio",
  "Google Gemini",
  "Audio understanding",
  "gemini-2.5-flash",
);
section("Image providers");
configure(
  "cfg-image-key",
  "cfg-image",
  "OpenAI",
  "Image generation",
  "gpt-image-2",
  "Saved key · Paste to replace",
);
configure(
  "cfg-image-gemini",
  "cfg-image",
  "Google Gemini",
  "Image generation",
  "gemini-2.5-flash-image",
);
configure("cfg-image-xai", "cfg-image", "xAI", "Image generation", "grok-imagine-image-2.0");
section("Video and decision providers");
configure("cfg-video-key", "cfg-video", "Google Gemini", "Native video", "gemini-3.1-pro");
configure("cfg-video-openai", "cfg-video", "OpenAI", "Frames and speech", "gpt-6-luna");
configure(
  "cfg-decision-key",
  "cfg-decision",
  "Google Gemini",
  "Decision model",
  "gemini-2.5-flash-lite",
  "Language key · Paste to override",
);
section("Embedding providers");
configure(
  "cfg-embedding-key",
  "cfg-embeddings",
  "OpenAI",
  "Skill matching",
  "text-embedding-3-small",
);
detail(
  "cfg-bge",
  "BGE Base",
  "cfg-embeddings",
  <>
    {success(
      "download",
      "Download BGE Base?",
      "Atlas will save the embedding model on Hannah’s MacBook and use it to find relevant skills.",
    )}
    {row("computer", "Hannah’s MacBook", "Online")}
  </>,
  actions(btn("Cancel", "cfg-embeddings"), btn("Download", "cfg-embeddings", true)),
);
detail(
  "cfg-bge-small",
  "BGE Small",
  "cfg-embeddings",
  <>
    {pill("Ready", "check")}
    {intro("Use BGE Small", "Match skills on Hannah’s MacBook with a lightweight local model.")}
    {list(
      row("list", "Use built-in list instead", "Skip embedding search.", "cfg-embeddings"),
      row("trash", "Remove download", "Free space on your Mac.", "cfg-embeddings"),
    )}
  </>,
  actions(btn("Use model", "cfg-embeddings", true)),
);

section("Model assignment");
detail(
  "cfg-subagents",
  "Subagents",
  "cfg-models",
  <>
    {intro("Delegate work", "Choose a model for tasks Atlas hands to a subagent.")}
    {label("Source")}
    {list(
      row("chat", "Same as chat", "DeepSeek Flash", null, <I n="check" />),
      row("people", "Subscription", "Use Claude or ChatGPT", "cfg-custom"),
      row("key", "API provider", "Use a different model", "cfg-apis"),
      row("computer", "Local server", null, "cfg-local"),
    )}
    {effort}
  </>,
  save("cfg-models"),
);
detail(
  "cfg-background",
  "Background tasks",
  "cfg-models",
  <>
    {intro("Work in the background", "Use the main model or pick a separate provider.")}
    {list(
      row("chat", "Main model", "DeepSeek Flash"),
      row("globe", "Provider", "Google Gemini", "cfg-apis"),
      row("computer", "Local server", "Set address and model", "cfg-local"),
    )}
    {field("Model ID", "gemini-2.5-flash")}
  </>,
  save("cfg-models"),
);
detail(
  "cfg-model-error",
  "Models",
  "cfg-overview",
  <>
    {success(
      "alert",
      "Models didn’t load",
      "Atlas couldn’t read the available providers from your computer. Reconnect and try again.",
    )}
    {row("computer", "Hannah’s MacBook", "Check connection", "where")}
  </>,
  actions(btn("Try again", "cfg-overview", true)),
);
