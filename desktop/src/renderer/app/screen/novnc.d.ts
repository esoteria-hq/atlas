// The part of noVNC's RFB client the Screen uses (noVNC ships no types).
declare module "@novnc/novnc" {
  export interface RfbOptions {
    wsProtocols?: string[];
  }

  export default class RFB extends EventTarget {
    constructor(target: HTMLElement, url: string, options?: RfbOptions);
    viewOnly: boolean;
    scaleViewport: boolean;
    resizeSession: boolean;
    qualityLevel: number;
    compressionLevel: number;
    disconnect(): void;
    /** No `down` sends a press and a release; ignored while `viewOnly`. */
    sendKey(keysym: number, code: string | null, down?: boolean): void;
  }
}
