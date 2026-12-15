// Shared types for local 1Password app and CLI detection across main, preload, and renderer.
export type OnePasswordPlatform = "darwin" | "win32" | "linux";

export interface OnePasswordDeviceDetection {
  detected: boolean;
  platform: OnePasswordPlatform | null;
  app_version: string | null;
  cli_available: boolean;
  app_path: string | null;
  cli_path: string | null;
}

export const NO_ONEPASSWORD_DETECTED: OnePasswordDeviceDetection = {
  detected: false,
  platform: null,
  app_version: null,
  cli_available: false,
  app_path: null,
  cli_path: null,
};
