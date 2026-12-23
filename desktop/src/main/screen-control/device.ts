// The device line starts before the controller. Resolve it at request time and keep the
// lease acknowledgement and cancellation checks on the same path as the desktop.
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import type { ScreenControlController } from "./index";
import type { ScreenActionMethod } from "./handlers";
import type { ScreenLeaseMethod } from "./lease";

export function screenDeviceHandlers(
  screenControl: (() => ScreenControlController | undefined) | undefined,
  helper: Parameters<ScreenControlController["actionHandlers"]>[0],
): Pick<DeviceHandlers, ScreenLeaseMethod | ScreenActionMethod> {
  const requireScreen = (): ScreenControlController => {
    const controller = screenControl?.();
    if (!controller)
      throw new DeviceRefused("failed", "Full-screen control isn't ready on this computer.");
    return controller;
  };
  return {
    "screen.lease_start": async (params, signal) =>
      requireScreen().handlers()["screen.lease_start"](params, signal),
    "screen.lease_suspend": async (params, signal) =>
      requireScreen().handlers()["screen.lease_suspend"](params, signal),
    "screen.lease_resume": async (params, signal) =>
      requireScreen().handlers()["screen.lease_resume"](params, signal),
    "screen.lease_end": async (params) => {
      const controller = screenControl?.();
      return controller
        ? controller.handlers()["screen.lease_end"](params)
        : { lease_id: params.lease_id, ended: true };
    },
    "screen.screenshot": async (params, signal) =>
      requireScreen().actionHandlers(helper)["screen.screenshot"](params, signal),
    "screen.click": async (params, signal) =>
      requireScreen().actionHandlers(helper)["screen.click"](params, signal),
    "screen.drag": async (params, signal) =>
      requireScreen().actionHandlers(helper)["screen.drag"](params, signal),
    "screen.move": async (params, signal) =>
      requireScreen().actionHandlers(helper)["screen.move"](params, signal),
    "screen.scroll": async (params, signal) =>
      requireScreen().actionHandlers(helper)["screen.scroll"](params, signal),
    "screen.key": async (params, signal) =>
      requireScreen().actionHandlers(helper)["screen.key"](params, signal),
    "screen.type": async (params, signal) =>
      requireScreen().actionHandlers(helper)["screen.type"](params, signal),
    "screen.hit_test": async (params, signal) =>
      requireScreen().actionHandlers(helper)["screen.hit_test"](params, signal),
  };
}
