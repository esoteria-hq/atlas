import "../../desktop/src/renderer/components/orb/atlas-orb";
declare module "../../desktop/src/renderer/components/orb/atlas-orb" {
  function orbDots(options?: {
    level?: "small" | "full";
    yaw?: number;
    gather?: number;
    n?: number;
  }): {
    x: number;
    y: number;
    z: number;
    r: number;
    role: "ink" | "find";
    u: number;
    w: number;
  }[];
}
