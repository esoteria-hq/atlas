// Internal desktop layer boundaries imported by `desktop/lint/config.mjs`.

const up = (...dirs) => `^(?:\\.\\./)+(?:${dirs.join("|")})(?:/|$)`;

export const SHARED_LAYERS = {
  patterns: [
    {
      regex: up("main", "renderer", "canvas"),
      message:
        "src/shared is a leaf shared by main and renderer: never import main, renderer, or canvas.",
    },
    {
      regex: up("preload"),
      allowTypeImports: true,
      message: "src/shared may only use `import type` from src/preload.",
    },
  ],
};

export const CONTRACT_LAYERS = {
  patterns: [
    {
      regex: up("main", "renderer", "preload", "canvas"),
      message: "src/contract is a leaf layer: only src/shared may be imported here.",
    },
  ],
};

export const PRELOAD_LAYERS = {
  patterns: [
    {
      regex: up("main", "renderer", "canvas"),
      message:
        "src/preload only talks to src/shared and src/contract: never import main, renderer, or canvas.",
    },
  ],
};

export const MAIN_LAYERS = {
  patterns: [
    {
      regex: up("renderer", "canvas"),
      message: "src/main never imports renderer or canvas code: put shared helpers in src/shared/.",
    },
  ],
};

export const MAIN_PROVIDER_DIRS = [
  "apple-mail",
  "apple-notes",
  "coding-jobs",
  "coding-tool-setup",
  "imessage",
  "mac-apps",
  "mac-commands",
  "mac-contacts",
  "mac-files",
  "obsidian",
  "project-folders",
  "glances",
  "mac-route",
];

export const MAIN_PROVIDER_LAYERS = {
  patterns: [
    {
      group: ["electron", "electron/*"],
      message:
        "Main device providers stay headless and Electron-free: inject desktop callbacks from main root.",
    },
    {
      regex: up(
        "windows",
        "capsule",
        "tray",
        "app-menu",
        "index",
        "compose",
        "dictate",
        "meetings",
        "self-hosting",
      ),
      message:
        "Main device providers never import Electron UI shells or sibling desktop subsystems.",
    },
  ],
};

export const RENDERER_LIB_LAYERS = {
  patterns: [
    {
      regex: up("store", "api", "components", "app", "preload", "canvas"),
      message:
        "src/renderer/lib is a pure leaf inside renderer: never import store, api, components, app, preload, or canvas.",
    },
  ],
};

export const RENDERER_COMPONENT_LAYERS = {
  patterns: [
    {
      regex: up("app", "canvas"),
      message:
        "src/renderer/components stays reusable: never import page code under src/renderer/app or canvas.",
    },
  ],
};

export const RENDERER_UI_LAYERS = {
  patterns: [
    {
      regex: up("app", "api", "store", "shared", "contract", "preload"),
      message:
        "src/renderer/components/ui holds pure UI primitives: never import app, api, store, shared, contract, or preload.",
    },
  ],
};

export const RENDERER_API_LAYERS = {
  patterns: [
    {
      regex: up("app", "canvas"),
      message:
        "src/renderer/api stays page-agnostic: never import page code under src/renderer/app or canvas.",
    },
  ],
};

export const RENDERER_STORE_LAYERS = {
  patterns: [
    {
      regex: up("app", "canvas"),
      message:
        "src/renderer/store stays page-agnostic: never import page code under src/renderer/app or canvas.",
    },
  ],
};
