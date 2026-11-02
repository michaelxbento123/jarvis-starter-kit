import { useBridgeState } from "./hooks/useBridgeState";
import { AgentsView } from "./views/AgentsView";

// The old Inbox/Ads/Website layouts (views/LaptopView, TripleMonitorView) are
// kept in the repo but the main screen is now the agent team (AgentsView).

export function App() {
  const { state, connected, submitTurn, approve, reject } = useBridgeState();
  const viewProps = { state, onSubmit: submitTurn, onApprove: approve, onReject: reject };

  return (
    <>
      {!connected && (
        <div
          style={{
            position: "fixed",
            top: 0,
            left: 0,
            right: 0,
            zIndex: 200,
            textAlign: "center",
            fontFamily: "var(--font-body)",
            fontSize: 11,
            letterSpacing: 1,
            color: "#010304",
            background: "#ffb020",
            padding: "3px 0",
          }}
        >
          Not connected to Jarvis right now (is the Mac on, awake and running Jarvis?) — showing the last known state.
        </div>
      )}
      <AgentsView {...viewProps} />
    </>
  );
}
