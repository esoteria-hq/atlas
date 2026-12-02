// Builds window.atlas, the renderer's only way out of the page, from every edge under
// preload/edges/ (preload/edge.ts), over Electron handed to them as a Pipe. One preload serves
// both windows that have one (main/windows.ts, main/capsule.ts).
/// <reference types="vite/client" />
import { contextBridge, ipcRenderer, type IpcRendererEvent } from "electron";
import { buildBridge, type Pipe, readEdgeFiles } from "./edge";

const pipe: Pipe = {
  platform: process.platform,
  invoke: (channel, ...args) => ipcRenderer.invoke(channel.channel, ...args),
  send: (channel, ...args) => ipcRenderer.send(channel.channel, ...args),
  sendSync: (channel) => {
    const given: unknown = ipcRenderer.sendSync(channel.channel);
    return given;
  },
  on: (channel, listener) => {
    const hear = (_event: IpcRendererEvent, value: Parameters<typeof listener>[0]) =>
      listener(value);
    ipcRenderer.on(channel.channel, hear);
    return () => ipcRenderer.off(channel.channel, hear);
  },
};

contextBridge.exposeInMainWorld(
  "atlas",
  buildBridge(readEdgeFiles(import.meta.glob("./edges/*.ts", { eager: true })), pipe),
);
