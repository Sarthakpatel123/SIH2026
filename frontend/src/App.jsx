import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { useLiveState } from "./hooks/useLiveState";
import { useTopology } from "./hooks/useTopology";
import { useTheme } from "./hooks/useTheme";
import { fmtNum } from "./lib/network";
import TopBar from "./components/TopBar";
import RailMap from "./components/RailMap";
import SearchBox from "./components/SearchBox";
import Legend from "./components/Legend";
import Inspector from "./components/Inspector";
import ErrorBoundary from "./components/ErrorBoundary";

const ZONE_HASH = /^#zone=([A-Za-z]+)$/;

export default function App() {
  const { meta, live, connected } = useLiveState();
  const topology = useTopology(meta?.server_id, meta?.topology_version);
  const topo = topology.data && topology.data.serverId === meta?.server_id ? topology.data : null;

  const { theme, choose: chooseTheme } = useTheme();
  const [selection, setSelection] = useState(null);
  // Where Back returns to: the zone page a station or train was opened from.
  const [trail, setTrail] = useState([]);
  const [focus, setFocus] = useState(null);
  const [tab, setTab] = useState("overview");
  const [showRepairs, setShowRepairs] = useState(false);
  const [servers, setServers] = useState([]);
  const [toast, setToast] = useState(null);
  const [draft, setDraft] = useState({ origin: "", destination: "" });
  const selectionRef = useRef(selection);
  selectionRef.current = selection;
  const trailRef = useRef(trail);
  trailRef.current = trail;
  // A zone named in the address (#zone=NCR) opens once the network has loaded.
  const pendingZone = useRef(ZONE_HASH.exec(window.location.hash)?.[1]?.toUpperCase() || null);

  useEffect(() => {
    if (!connected) return;
    api.getServers().then((r) => setServers(r.servers || [])).catch(() => {});
  }, [connected, meta?.server_id]);

  useEffect(() => {
    setSelection(null);
    setTrail([]);
    setDraft({ origin: "", destination: "" });
  }, [meta?.server_id]);

  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(() => setToast(null), toast.tone === "danger" ? 7000 : 4200);
    return () => clearTimeout(t);
  }, [toast]);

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

  const navigate = useCallback((target) => {
    const current = selectionRef.current;
    setTrail((t) => {
      if (!target || target.type === "zone") return [];
      return current?.type === "zone" ? [current] : t;
    });
    setSelection(target);
  }, []);

  const goBack = useCallback(() => {
    const t = trailRef.current;
    if (t.length) {
      setTrail(t.slice(0, -1));
      setSelection(t[t.length - 1]);
      return;
    }
    if (selectionRef.current?.type === "zone") setTab("zones");
    setSelection(null);
  }, []);

  const focusOn = useCallback((target) => setFocus({ ...target, n: Date.now() }), []);
  const pick = useCallback((target) => { navigate(target); if (target) focusOn(target); }, [navigate, focusOn]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape" && !e.target.closest?.("input, select, textarea")) goBack();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [goBack]);

  // The zone being looked at: the zone page itself, or the zone a station or
  // train was opened from. The map dims everything outside it.
  const zoneContext = selection?.type === "zone" ? selection.id : trail.find((s) => s.type === "zone")?.id || null;

  // Zone pages are linkable: keep #zone=CODE in the address while one is open.
  useEffect(() => {
    if (pendingZone.current) return;
    const want = zoneContext ? `#zone=${zoneContext}` : "";
    if (window.location.hash !== want) {
      window.history.replaceState(null, "", want || window.location.pathname + window.location.search);
    }
  }, [zoneContext]);

  useEffect(() => {
    if (!topo) return;
    const code = pendingZone.current;
    pendingZone.current = null;
    if (code && topo.zoneByCode.has(code)) pick({ type: "zone", id: code });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [topo]);

  useEffect(() => {
    const onHash = () => {
      const code = ZONE_HASH.exec(window.location.hash)?.[1]?.toUpperCase();
      if (code && code !== zoneContext && topo?.zoneByCode.has(code)) pick({ type: "zone", id: code });
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [topo, zoneContext, pick]);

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
        onChooseTheme={chooseTheme}
      />
      <div className={`workspace ${selection?.type === "zone" ? "is-wide" : ""}`}>
        <main className="map-pane">
          <ErrorBoundary message="The map could not start. It needs a browser with WebGL enabled.">
            <RailMap
              topo={topo}
              live={live}
              selection={selection}
              onSelect={navigate}
              theme={theme}
              showRepairs={showRepairs}
              focus={focus}
              zone={zoneContext}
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
          select={navigate}
          pick={pick}
          focusOn={focusOn}
          tab={tab}
          setTab={setTab}
          act={act}
          draft={draft}
          setDraft={setDraft}
          trail={trail}
          goBack={goBack}
        />
      </div>
    </div>
  );
}
