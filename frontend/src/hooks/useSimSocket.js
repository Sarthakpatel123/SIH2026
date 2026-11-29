import { useEffect, useRef, useState } from "react";

// Connect through the same host/port serving the frontend.
// Nginx proxies /ws/state to the backend container.
function getWsUrl() {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/state`;
}

/**
 * Connects to the backend's live simulation feed and keeps `state` in sync.
 * Reconnects automatically with backoff if the backend restarts.
 */
export function useSimSocket(enabled = true) {
  const [state, setState] = useState(null);
  const [connected, setConnected] = useState(false);
  const retryDelay = useRef(1000);

  useEffect(() => {
    if (!enabled) {
      setState(null);
      setConnected(false);
      return undefined;
    }

    let ws;
    let closedByUs = false;
    let retryTimer;

    const connect = () => {
      ws = new WebSocket(getWsUrl());

      ws.onopen = () => {
        setConnected(true);
        retryDelay.current = 1000;
      };

      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "state_static") {
            setState((prev) => ({ ...(prev || {}), ...msg }));
            return;
          }
          if (msg.type === "state_delta") {
            setState((prev) => ({ ...(prev || {}), ...msg }));
            return;
          }
          // Backward compatibility with the old full-snapshot protocol.
          setState(msg);
        } catch (e) {
          console.error("Bad state payload", e);
        }
      };

      ws.onclose = () => {
        setConnected(false);
        if (!closedByUs) {
          retryTimer = setTimeout(connect, retryDelay.current);
          retryDelay.current = Math.min(retryDelay.current * 1.5, 8000);
        }
      };

      ws.onerror = () => ws.close();
    };

    connect();
    return () => {
      closedByUs = true;
      clearTimeout(retryTimer);
      ws && ws.close();
    };
  }, [enabled]);

  return { state, connected };
}
