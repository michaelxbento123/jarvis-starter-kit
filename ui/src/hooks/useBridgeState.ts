import { useCallback, useEffect, useRef, useState } from "react";
import type { BridgeEvent, SharedState } from "@shared/types";

import { BRIDGE_HTTP, BRIDGE_WS } from "../bridgeUrl";

const EMPTY_STATE: SharedState = {
  jarvis_mode: "idle",
  last_response: "",
  inbox_messages: [],
  ads_accounts: {
    main: { spend: 0, conversions: 0, ctr: 0, cpa: 0, trend: [], updated_at: 0 },
    brand: { spend: 0, conversions: 0, ctr: 0, cpa: 0, trend: [], updated_at: 0 },
  },
  website: { visitors: 0, orders: 0, conversion_rate: 0, trend: [], updated_at: 0 },
  real_estate_deals: [],
  social_queue: [],
  pending_approvals: [],
  dynamic_views: [],
  expanded_panel: null,
};

export function useBridgeState() {
  const [state, setState] = useState<SharedState>(EMPTY_STATE);
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    let cancelled = false;
    let retryTimer: number | undefined;

    function connect() {
      const ws = new WebSocket(BRIDGE_WS);
      wsRef.current = ws;

      ws.onopen = () => !cancelled && setConnected(true);
      ws.onclose = () => {
        if (cancelled) return;
        setConnected(false);
        retryTimer = window.setTimeout(connect, 2000);
      };
      ws.onerror = () => ws.close();
      ws.onmessage = (evt) => {
        const event: BridgeEvent = JSON.parse(evt.data);
        applyEvent(event, setState);
      };
    }

    connect();
    return () => {
      cancelled = true;
      window.clearTimeout(retryTimer);
      wsRef.current?.close();
    };
  }, []);

  const submitTurn = useCallback(async (prompt: string) => {
    await fetch(`${BRIDGE_HTTP}/api/turn`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt }),
    });
  }, []);

  const approve = useCallback(async (id: string) => {
    await fetch(`${BRIDGE_HTTP}/api/approvals/${id}/approve`, { method: "POST" });
  }, []);

  const reject = useCallback(async (id: string) => {
    await fetch(`${BRIDGE_HTTP}/api/approvals/${id}/reject`, { method: "POST" });
  }, []);

  return { state, connected, submitTurn, approve, reject };
}

function applyEvent(event: BridgeEvent, setState: (fn: (prev: SharedState) => SharedState) => void) {
  switch (event.type) {
    case "state_snapshot":
      setState(() => event.state);
      break;
    case "jarvis_mode":
      setState((prev) => ({ ...prev, jarvis_mode: event.mode }));
      break;
    case "assistant_delta":
      setState((prev) => ({ ...prev, last_response: prev.last_response + event.text_delta }));
      break;
    case "response_final":
      setState((prev) => ({ ...prev, last_response: event.text }));
      break;
    case "state_patch":
      setState((prev) => ({ ...prev, ...event.patch }));
      break;
    case "tool_started":
    case "tool_completed":
      // No direct state change; panels re-sync via the next state_snapshot.
      break;
  }
}
