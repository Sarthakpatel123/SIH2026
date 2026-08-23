import { useEffect, useRef, useState } from "react";

<<<<<<< HEAD
// Connect through the same host/port serving the frontend.
// Nginx proxies /ws/state to the backend container.
function getWsUrl() {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/state`;
}
=======
const WS_URL = import.meta.env.VITE_WS_URL || "ws://localhost:8000/ws/state";
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16

/**
 * Connects to the backend's live simulation feed and keeps `state` in sync.
 * Reconnects automatically with backoff if the backend restarts.
 */
export function useSimSocket() {
  const [state, setState] = useState(null);
  const [connected, setConnected] = useState(false);
  const retryDelay = useRef(1000);

  useEffect(() => {
    let ws;
    let closedByUs = false;
    let retryTimer;

    const connect = () => {
<<<<<<< HEAD
      ws = new WebSocket(getWsUrl());
=======
      ws = new WebSocket(WS_URL);
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16

      ws.onopen = () => {
        setConnected(true);
        retryDelay.current = 1000;
      };

      ws.onmessage = (evt) => {
        try {
          setState(JSON.parse(evt.data));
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
  }, []);

  return { state, connected };
}
