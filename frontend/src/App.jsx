import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { useLiveState } from "./hooks/useLiveState";
import { useTopology } from "./hooks/useTopology";
import { fmtNum } from "./lib/network";
import TopBar from "./components/TopBar";
import RailMap from "./components/RailMap";
import SearchBox from "./components/SearchBox";
import Legend from "./components/Legend";
import Inspector from "./components/Inspector";
import ErrorBoundary from "./components/ErrorBoundary";

export default function App() {
  const { meta, live, connected } = useLiveState();
  const topology = useTopology(meta?.server_id, meta?.topology_version);
  const topo = topology.data && topology.data.serverId === meta?.server_id ? topology.data : null;

  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || "light");
  const [selection, setSelection] = useState(null);
  const [focus, setFocus] = useState(null);
  const [tab, setTab] = useState("overview");
  const [showRepairs, setShowRepairs] = useState(false);
  const [servers, setServers] = useState([]);
  const [toast, setToast] = useState(null);
  const [draft, setDraft] = useState({ origin: "", destination: "" });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("rail-twin-theme", theme); } catch { /* private mode */ }
  }, [theme]);

  useEffect(() => {
    if (!connected) return;
    api.getServers().then((r) => setServers(r.servers || [])).catch(() => {});
  }, [connected, meta?.server_id]);

  useEffect(() => {
    setSelection(null);
    setDraft({ origin: "", destination: "" });
  }, [meta?.server_id]);

  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(() => setToast(null), toast.tone === "danger" ? 7000 : 4200);
    return () => clearTimeout(t);
  }, [toast]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape" && !e.target.closest?.("input, select, textarea")) setSelection(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const notify = useCallback((text, tone = "ok") => setToast({ text, tone, id: Date.now() }), []);

  // Runs one control action; failures surface as a message instead of a crash.
  const act = useCallback(async (fn, success) => {
    try {
      const r = await fn();
      if (success) notify(typeof success === "function" ? success(r) : success);
      return r || true;
    } catch (e) {
      notify(e.message || String(e), "danger");
      return null;
    }
  }, [notify]);

  const focusOn = useCallback((target) => setFocus({ ...target, n: Date.now() }), []);
  const pick = useCallback((target) => { setSelection(target); if (target) focusOn(target); }, [focusOn]);

  let mapStatus = null;
  if (!meta) {
    mapStatus = connected ? "Waiting for the simulation server…" : "Connecting to the simulation server…";
  } else if (topology.status === "error") {
    mapStatus = (
      <>
        <span>{topology.error}</span>
        <button type="button" className="btn btn-small" onClick={topology.retry}>Try again</button>
      </>
    );
  } else if (!topo) {
    mapStatus = `Loading ${meta.server_id === "india_full" ? "the India network" : meta.server_name}: ${fmtNum(meta.station_count)} stations, ${fmtNum(meta.edge_count)} sections…`;
  }

  return (
    <div className="app">
      <TopBar
        meta={meta}
        live={live}
        connected={connected}
        servers={servers}
        onSelectServer={(id) => act(() => api.selectServer(id))}
        act={act}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
      />
      <div className="workspace">
        <main className="map-pane">
          <ErrorBoundary message="The map could not start. It needs a browser with WebGL enabled.">
            <RailMap
              topo={topo}
              live={live}
              selection={selection}
              onSelect={setSelection}
              theme={theme}
              showRepairs={showRepairs}
              focus={focus}
            />
          </ErrorBoundary>
          <SearchBox topo={topo} trains={live?.trains} onPick={pick} />
          {topo && <Legend topo={topo} showRepairs={showRepairs} onToggleRepairs={setShowRepairs} />}
          {mapStatus && <div className="map-status" role="status">{mapStatus}</div>}
          {toast && (
            <div key={toast.id} className={`toast toast-${toast.tone}`} role={toast.tone === "danger" ? "alert" : "status"}>
              {toast.text}
            </div>
          )}
        </main>
        <Inspector
          topo={topo}
          meta={meta}
          live={live}
          selection={selection}
          select={setSelection}
          pick={pick}
          focusOn={focusOn}
          tab={tab}
          setTab={setTab}
          act={act}
          draft={draft}
          setDraft={setDraft}
        />
      </div>
    </div>
  );
}
