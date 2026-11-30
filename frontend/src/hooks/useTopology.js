import { useCallback, useEffect, useState } from "react";
import { indexTopology } from "../lib/network";

/**
 * Stations + track geometry for one server, fetched once per topology
 * version (the backend serves it gzipped with an ETag).
 */
export function useTopology(serverId, version) {
  const [state, setState] = useState({ status: "idle", data: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt((n) => n + 1), []);

  useEffect(() => {
    if (!serverId) return undefined;
    let cancelled = false;
    setState((s) => ({ status: "loading", data: s.data?.serverId === serverId ? s.data : null, error: null }));
    fetch(`/api/topology?server_id=${encodeURIComponent(serverId)}`, { cache: "no-cache" })
      .then((r) => {
        if (!r.ok) throw new Error(`The backend answered ${r.status} for the network topology.`);
        return r.json();
      })
      .then((raw) => {
        if (!cancelled) setState({ status: "ready", data: indexTopology(raw), error: null });
      })
      .catch((err) => {
        if (!cancelled) setState({ status: "error", data: null, error: err.message || String(err) });
      });
    return () => {
      cancelled = true;
    };
  }, [serverId, version, attempt]);

  return { ...state, retry };
}
