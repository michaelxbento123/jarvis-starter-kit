// Where the Jarvis bridge is. On the Mac (Electron / Vite on port 5173) it's 127.0.0.1:8765.
// On the phone the dashboard is served BY the bridge (through Tailscale), so it's the same address the page came from.
const onMacDev = typeof window === "undefined" || window.location.port === "5173" || window.location.protocol === "file:";

export const IS_REMOTE = !onMacDev;
export const BRIDGE_HTTP: string = import.meta.env.VITE_BRIDGE_HTTP_URL ?? (onMacDev ? "http://127.0.0.1:8765" : window.location.origin);
export const BRIDGE_WS: string = import.meta.env.VITE_BRIDGE_WS_URL ??
  (onMacDev ? "ws://127.0.0.1:8765/ws/state" : `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}/ws/state`);
