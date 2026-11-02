import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "./App";
import "./tokens.css";
import { IS_REMOTE } from "./bridgeUrl";

// Phone / home-screen app: reload automatically when the Mac has a newer dashboard (after Jarvis restarts with
// changes), so it never keeps showing an old copy. Checks when the app comes back to the foreground and every minute.
if (IS_REMOTE) {
  const mine = (document.querySelector('script[src*="assets/index-"]') as HTMLScriptElement | null)?.src.split("/").pop() || "";
  const check = () => {
    fetch("/api/ui/build", { cache: "no-store" }).then((r) => r.json()).then((d) => {
      if (d && d.build && mine && d.build !== mine) window.location.reload();
    }).catch(() => {});
  };
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") check(); });
  window.setInterval(check, 60000);
  window.setTimeout(check, 3000);
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
