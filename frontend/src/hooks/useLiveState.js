import { useEffect, useRef, useState } from "react";

function wsUrl() {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/state`;
}

/**
 * Live feed of the active simulation. `meta` (server identity, defaults,
 * topology version) arrives on connect and whenever the active server
 * changes; `live` is replaced on every tick (~0.55 s). Reconnects with
 * backoff if the backend restarts.
 */
export function useLiveState() {
  const [meta, setMeta] = useState(null);
  const [live, setLive] = useState(null);
  const [connected, setConnected] = useState(false);
  const serverRef = useRef(null);
  // A tick carries a train's route only when it changed; keep the last one.
  const routesRef = useRef(new Map());

  useEffect(() => {
    let ws;
    let closedByUs = false;
    let retryTimer;
    let delay = 800;

    const connect = () => {
      ws = new WebSocket(wsUrl());
      ws.onopen = () => {
        setConnected(true);
        delay = 800;
      };
      ws.onmessage = (evt) => {
        let msg;
        try {
          msg = JSON.parse(evt.data);
        } catch {
          return;
        }
        if (msg.type === "state_static") {
          if (serverRef.current !== msg.server_id) {
            setLive(null);
            routesRef.current = new Map();
          }
          serverRef.current = msg.server_id;
          setMeta(msg);
        } else if (msg.type === "state_delta" && msg.server_id === serverRef.current) {
          // Stops and timetable come with the route and change with it.
          const routes = routesRef.current;
          for (const t of msg.trains || []) {
            if (t.route) routes.set(t.id, { route: t.route, calls: t.calls || [], sched: t.sched || [] });
            else Object.assign(t, routes.get(t.id) || { route: [], calls: [], sched: [] });
          }
          setLive(msg);
        }
      };
      ws.onclose = () => {
        setConnected(false);
        if (!closedByUs) {
          retryTimer = setTimeout(connect, delay);
          delay = Math.min(delay * 1.6, 8000);
        }
      };
      ws.onerror = () => ws.close();
    };

    connect();
    return () => {
      closedByUs = true;
      clearTimeout(retryTimer);
      ws?.close();
    };
  }, []);

  return { meta, live, connected };
}
