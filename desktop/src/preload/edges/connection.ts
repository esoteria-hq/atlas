// window.atlas.connection and .thisDevice: the user's server the window dials, and this
// computer's id on the device line. Main answers in main/connection.ts (`answerConnection`).
import type { ServerConnection } from "../bridge";
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** The user's server, read fresh on every call; null when Atlas isn't set up. */
    connection(): Promise<ServerConnection | null>;
    /** This computer's id on the device line, as the engine lists it among the user's devices. */
    thisDevice(): Promise<string>;
  }
}

export const connectionEdge = edge("connection", invoke("atlas:connection"));

export const thisDeviceEdge = edge("thisDevice", invoke("atlas:this-device"));
