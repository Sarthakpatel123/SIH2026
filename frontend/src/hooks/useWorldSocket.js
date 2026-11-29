import { useEffect, useRef, useState } from "react";

function getWsUrl() {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/world`;
}

/**
 * National map feed uses a static-topology + compact-live-delta protocol.
 * The old feed resent thousands of station/edge geometry objects every tick,
 * forcing JSON.parse and a full React reconciliation roughly twice per second.
 */
export function useWorldSocket() {
  const [world, setWorld] = useState(null);
  const [connected, setConnected] = useState(false);
  const retryDelay = useRef(1000);

  useEffect(() => {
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
          if (msg.type === "world_static") {
            setWorld((prev) => ({
              ...msg,
              zones: msg.zones.map((z) => ({ ...z, trains: [], edgesLive: [] })),
            }));
            return;
          }
          if (msg.type === "world_delta") {
            setWorld((prev) => {
              if (!prev) return prev;
              const deltas = new Map(msg.zones.map((z) => [z.server_id, z]));
              return {
                ...prev,
                active_server_id: msg.active_server_id,
                zones: prev.zones.map((z) => {
                  const d = deltas.get(z.server_id);
                  return d ? { ...z, ...d, stations: z.stations, edges: z.edges } : z;
                }),
              };
            });
            return;
          }
          // Backward compatibility with an older backend.
          if (msg.type === "world" || msg.zones) setWorld(msg);
        } catch (e) {
          console.error("Bad world payload", e);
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

  return { world, connected };
}
