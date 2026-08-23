<<<<<<< HEAD
import { Play, Pause, RotateCcw, Zap, ShieldCheck, LayoutDashboard, Route, PackageSearch, Server, Sun, Moon } from "lucide-react";
import { useEffect, useState } from "react";
import { useSimSocket } from "./hooks/useSimSocket";
import { api } from "./api";
=======
import {Play,Pause,RotateCcw,Zap,ShieldCheck,LayoutDashboard,Route,PackageSearch} from "lucide-react";
import {useState} from "react";
import {useSimSocket} from "./hooks/useSimSocket";
import {api} from "./api";
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
import NetworkView from "./components/NetworkView";
import EventLog from "./components/EventLog";
import MetricsBar from "./components/MetricsBar";
import TrainTable from "./components/TrainTable";
import DispatcherPanel from "./components/DispatcherPanel";
import PunctualityGauge from "./components/PunctualityGauge";
import RoutingPanel from "./components/RoutingPanel";
import WhatIfPanel from "./components/WhatIfPanel";
import FreightOrderForm from "./components/FreightOrderForm";
<<<<<<< HEAD
import ServerSelectorModal from "./components/ServerSelectorModal";

const TABS = [
  { id: "overview", label: "OVERVIEW", icon: LayoutDashboard },
  { id: "dispatch", label: "DISPATCH", icon: Route },
  { id: "freight", label: "FREIGHT & PLANNING", icon: PackageSearch },
];

export default function App() {
  const { state, connected } = useSimSocket();
  const [selectedTrainId, setSelectedTrainId] = useState("");
  const [selectedEdgeId, setSelectedEdgeId] = useState("");
  const [tab, setTab] = useState("overview");
  const [isServerModalOpen, setIsServerModalOpen] = useState(false);
  const [theme, setTheme] = useState(() => localStorage.getItem("rail-twin-theme") || "dark");

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("rail-twin-theme", theme);
  }, [theme]);

  if (!state) {
    return (
      <div className="boot">
        <div className="boot-mark">RT</div>
        <div>
          <strong>RAIL-TWIN</strong>
          <span>{connected ? "INITIALISING CONTROL SYSTEM" : "CONNECTING TO CONTROL SERVER"}</span>
        </div>
      </div>
    );
  }

  const selectedTrain = state.trains.find((t) => t.id === selectedTrainId);
  const selectedEdge = state.edges.find((e) => e.id === selectedEdgeId);
  const defaultEdge = state.default_disaster_edge || "BC";
  const defaultDisasterType = state.default_disaster_type || "flood";
  const altDisasterEdge = state.edges.length > 4 ? state.edges[4].id : defaultEdge;
  // The backend supports several concurrent incidents on different edges, so
  // these quick-trigger buttons should only disable when THEIR OWN target
  // edge already has an active incident -- not whenever any incident exists
  // anywhere on the network.
  const isEdgeIncidentActive = (edgeId) =>
    (state.disasters?.length ? state.disasters : (state.disaster?.active ? [state.disaster] : []))
      .some((d) => d.edge_id === edgeId && d.active);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">RT</div>
          <div>
            <div className="brand-name">RAIL-TWIN</div>
            <div className="brand-sub">CONTROL SIMULATOR</div>
          </div>
        </div>

        <nav className="sidebar-nav">
          {TABS.map(({ id, label, icon: Icon }) => (
            <button key={id} className={`nav-item ${tab === id ? "active" : ""}`} onClick={() => setTab(id)}>
              <Icon size={15} /> {label}
            </button>
          ))}
        </nav>

        <div className="sidebar-status">
          <span><i className={`lamp ${connected ? "green" : "red"}`}></i> CONTROL LINK {connected ? "NOMINAL" : "OFFLINE"}</span>
          <span><i className="lamp green"></i> REALM: {state.server_name?.toUpperCase() || "SECTOR ALPHA"}</span>
          <span><i className="lamp green"></i> SIGNALS ONLINE</span>
          <span><i className="lamp green"></i> BLOCK DETECTION</span>
          <span><i className={`lamp ${state.routing.blocked_tracks ? "red" : "green"}`}></i>
            {state.routing.blocked_tracks ? `${state.routing.blocked_tracks} TRACK BLOCKED` : "NETWORK CLEAR"}
          </span>
          <span><i className={`lamp ${state.optimization_on ? "blue" : "amber"}`}></i>
            AUTO DISPATCH {state.optimization_on ? "ENABLED" : "DISABLED"}
          </span>
        </div>
      </aside>

      <main className="shell">
        <header className="topbar">
          <div
            className="server-selector-pill"
            onClick={() => setIsServerModalOpen(true)}
            title="Click to switch operational sector"
          >
            <div className="server-pill-icon">{state.server_icon || "🌐"}</div>
            <div className="server-pill-details">
              <div className="server-pill-tag">SECTOR {state.server_code || "SEC-01"} · {state.server_region || "ONLINE"}</div>
              <strong className="server-pill-title">{state.server_name || "Sector Alpha Nexus"}</strong>
            </div>
            <div className="server-pill-ping">
              <span className="ping-dot"></span>
              <span>{state.server_ping || 14}ms</span>
            </div>
            <button
              className="server-pill-switch-btn"
              onClick={(e) => { e.stopPropagation(); setIsServerModalOpen(true); }}
            >
              <Server size={12} />
              <span>SWITCH</span>
            </button>
          </div>

          <div className="header-tools">
            <button
              className="theme-toggle"
              onClick={() => setTheme((current) => current === "dark" ? "light" : "dark")}
              title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
            >
              {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
              <span>{theme === "dark" ? "LIGHT" : "DARK"}</span>
            </button>
            <div className="header-clock">
            <span>NETWORK TIME</span>
            <strong>{state.clock}</strong>
            <i className={connected ? "online" : "offline"}></i>
            </div>
          </div>

          <div className="controls">
            <button className="control primary" onClick={() => api.setRunning(!state.running)}>
              {state.running ? <Pause size={14} /> : <Play size={14} />} {state.running ? "PAUSE" : "START"}
            </button>
            {[1, 2, 5].map((s) => (
              <button key={s} className={`control ${state.speed_mult === s ? "selected" : ""}`} onClick={() => api.setSpeed(s)}>
                {s}×
              </button>
            ))}
            <button className={`control ${state.optimization_on ? "selected" : ""}`} onClick={() => api.setOptimizer(!state.optimization_on)}>
              <ShieldCheck size={14} /> AUTO ROUTING
            </button>
            <button
              className="control incident"
              disabled={isEdgeIncidentActive(defaultEdge)}
              onClick={() => api.triggerDisaster(defaultEdge, 42, defaultDisasterType)}
            >
              <Zap size={13} /> {defaultDisasterType === "track_failure" ? "FAILURE" : "FLOOD"} · {defaultEdge}
            </button>
            <button
              className="control failure"
              disabled={isEdgeIncidentActive(altDisasterEdge)}
              onClick={() => api.triggerDisaster(altDisasterEdge, 30, "track_failure")}
            >
              TRACK FAILURE · {altDisasterEdge}
            </button>
            <button className="icon-control" onClick={() => api.reset()} title="Reset">
              <RotateCcw size={15} />
            </button>
          </div>
        </header>

        {state.disaster.active && (
          <div className="incident-banner">
            <span className="incident-icon">!</span>
            <div>
              <strong>
                {(state.disasters?.length || 1) > 1
                  ? `${state.disasters.length} INFRASTRUCTURE INCIDENTS · ${state.disasters.map(d => `${d.incident_type === "flood" ? "FLOOD" : "FAILURE"} @ ${d.edge_id}`).join(" · ")}`
                  : `INFRASTRUCTURE INCIDENT · ${state.disaster.incident_type === "flood" ? "FLOOD" : "TRACK FAILURE"} · ${state.disaster.edge_id}`}
              </strong>
              <p>
                {state.routing.affected_trains?.length ? `${state.routing.affected_trains.join(", ")} affected. ` : ""}
                {state.optimization_on
                  ? "Automatic diversion is active; blocked infrastructure is excluded from route calculation."
                  : "Automatic routing is disabled; affected services may remain held until the section clears."}
                {" "}Freight-only corridors are temporarily open to passenger and emergency traffic for safety.
              </p>
            </div>
            <span className="incident-state">ACTIVE</span>
          </div>
        )}

        {(selectedTrain || selectedEdge) && (
          <div className="selection-strip">
            <span>SELECTED</span>
            {selectedTrain && <b>TRAIN {selectedTrain.id} · {selectedTrain.status.toUpperCase()}</b>}
            {selectedEdge && (
              <b>
                TRACK {selectedEdge.id} · {selectedEdge.blocked ? "BLOCKED" : "CLEAR"} ·
                {" "}{(selectedEdge.occupied_by || []).length}/{selectedEdge.capacity} TRAINS
                {selectedEdge.max_load > 0 ? ` · ${selectedEdge.freight_load ?? 0}/${selectedEdge.max_load}t` : ""}
              </b>
            )}
            <button onClick={() => { setSelectedTrainId(""); setSelectedEdgeId(""); }}>CLEAR SELECTION</button>
          </div>
        )}

        {tab === "overview" && (
          <>
            <MetricsBar clock={state.clock} totalDelay={state.total_delay} counts={state.counts} onTimePct={state.on_time_pct} routing={state.routing} />
            <section className="control-grid">
              <NetworkView
                stations={state.stations}
                edges={state.edges}
                trains={state.trains}
                platformOccupancy={state.platform_occupancy}
                junctionSignal={state.junction_signal}
                disaster={state.disaster}
                selectedTrainId={selectedTrainId}
                onSelectTrain={setSelectedTrainId}
                selectedEdgeId={selectedEdgeId}
                onSelectEdge={setSelectedEdgeId}
                serverCode={state.server_code}
                serverName={state.server_name}
              />
              <div className="side-stack">
                <PunctualityGauge value={state.on_time_pct} sampleSize={state.completed_arrivals ?? state.trains.filter((t) => t.actual_arrival > 0).length} />
                <RoutingPanel routing={state.routing} optimizationOn={state.optimization_on} />
                <EventLog events={state.events} />
              </div>
            </section>
          </>
        )}

        {tab === "dispatch" && (
          <>
            <DispatcherPanel
              trains={state.trains}
              stations={state.stations}
              edges={state.edges}
              disaster={state.disaster}
              disasters={state.disasters || []}
              selectedTrainId={selectedTrainId}
              selectedEdgeId={selectedEdgeId}
              onSelectTrain={setSelectedTrainId}
              onSelectEdge={setSelectedEdgeId}
            />
            <TrainTable trains={state.trains} />
          </>
        )}

        {tab === "freight" && (
          <section className="bottom-grid">
            <FreightOrderForm stations={state.stations} cargoOptions={state.recommended_cargo || []} />
            <WhatIfPanel defaultEdgeId={state.default_disaster_edge} serverName={state.server_name} edges={state.edges} />
          </section>
        )}

        <footer>
          <span>RAIL-TWIN CONTROL SYSTEM v4.0 · {state.server_name?.toUpperCase() || "SECTOR ALPHA"}</span>
          <span>SIMULATION STATE · {state.tick_count ?? "LIVE"}</span>
          <span>NOT FOR REAL-WORLD TRAIN MOVEMENT</span>
        </footer>
      </main>

      <ServerSelectorModal
        isOpen={isServerModalOpen}
        onClose={() => setIsServerModalOpen(false)}
        currentServerId={state.server_id}
        onServerSwitched={() => {
          setSelectedTrainId("");
          setSelectedEdgeId("");
        }}
      />
    </div>
  );
=======

const TABS=[
 {id:"overview",label:"OVERVIEW",icon:LayoutDashboard},
 {id:"dispatch",label:"DISPATCH",icon:Route},
 {id:"freight",label:"FREIGHT & PLANNING",icon:PackageSearch},
];

export default function App(){
 const {state,connected}=useSimSocket();
 const [selectedTrainId,setSelectedTrainId]=useState("");
 const [selectedEdgeId,setSelectedEdgeId]=useState("");
 const [tab,setTab]=useState("overview");
 if(!state)return <div className="boot"><div className="boot-mark">RT</div><div><strong>RAIL-TWIN</strong><span>{connected?"INITIALISING CONTROL SYSTEM":"CONNECTING TO CONTROL SERVER"}</span></div></div>;
 const selectedTrain=state.trains.find(t=>t.id===selectedTrainId);
 const selectedEdge=state.edges.find(e=>e.id===selectedEdgeId);
 return <div className="app-shell">
  <aside className="sidebar">
   <div className="brand"><div className="brand-mark">RT</div><div><div className="brand-name">RAIL-TWIN</div><div className="brand-sub">CONTROL SIMULATOR</div></div></div>
   <nav className="sidebar-nav">
    {TABS.map(({id,label,icon:Icon})=><button key={id} className={`nav-item ${tab===id?"active":""}`} onClick={()=>setTab(id)}><Icon size={15}/> {label}</button>)}
   </nav>
   <div className="sidebar-status">
    <span><i className={`lamp ${connected?"green":"red"}`}></i> CONTROL LINK {connected?"NOMINAL":"OFFLINE"}</span>
    <span><i className="lamp green"></i> SIGNALS ONLINE</span>
    <span><i className="lamp green"></i> BLOCK DETECTION</span>
    <span><i className={`lamp ${state.routing.blocked_tracks?"red":"green"}`}></i> {state.routing.blocked_tracks?`${state.routing.blocked_tracks} TRACK BLOCKED`:"NETWORK CLEAR"}</span>
    <span><i className={`lamp ${state.optimization_on?"blue":"amber"}`}></i> AUTO DISPATCH {state.optimization_on?"ENABLED":"DISABLED"}</span>
   </div>
  </aside>
  <main className="shell">
   <header className="topbar">
    <div className="header-clock"><span>NETWORK TIME</span><strong>{state.clock}</strong><i className={connected?"online":"offline"}></i></div>
    <div className="controls">
     <button className="control primary" onClick={()=>api.setRunning(!state.running)}>{state.running?<Pause size={14}/>:<Play size={14}/>} {state.running?"PAUSE":"START"}</button>
     {[1,2,5].map(s=><button key={s} className={`control ${state.speed_mult===s?"selected":""}`} onClick={()=>api.setSpeed(s)}>{s}×</button>)}
     <button className={`control ${state.optimization_on?"selected":""}`} onClick={()=>api.setOptimizer(!state.optimization_on)}><ShieldCheck size={14}/> AUTO ROUTING</button>
     <button className="control incident" disabled={state.disaster.active} onClick={()=>api.triggerDisaster("BC",42,"flood")}><Zap size={13}/> FLOOD · BC</button>
     <button className="control failure" disabled={state.disaster.active} onClick={()=>api.triggerDisaster("KE",30,"track_failure")}>TRACK FAILURE · KE</button>
     <button className="icon-control" onClick={()=>api.reset()} title="Reset"><RotateCcw size={15}/></button>
    </div>
   </header>

   {state.disaster.active&&<div className="incident-banner"><span className="incident-icon">!</span><div><strong>INFRASTRUCTURE INCIDENT · {state.disaster.incident_type==="flood"?"FLOOD":"TRACK FAILURE"} · {state.disaster.edge_id}</strong><p>{state.routing.affected_trains?.length?`${state.routing.affected_trains.join(", ")} affected. `:""}{state.optimization_on?"Automatic diversion is active; blocked infrastructure is excluded from route calculation.":"Automatic routing is disabled; affected services may remain held until the section clears."} Freight-only corridors are temporarily open to passenger and emergency traffic for safety.</p></div><span className="incident-state">ACTIVE</span></div>}
   {(selectedTrain||selectedEdge)&&<div className="selection-strip"><span>SELECTED</span>{selectedTrain&&<b>TRAIN {selectedTrain.id} · {selectedTrain.status.toUpperCase()}</b>}{selectedEdge&&<b>TRACK {selectedEdge.id} · {selectedEdge.blocked?"BLOCKED":"CLEAR"} · {(selectedEdge.occupied_by||[]).length}/{selectedEdge.capacity} TRAINS{selectedEdge.max_load>0?` · ${selectedEdge.freight_load??0}/${selectedEdge.max_load}t`:""}</b>}<button onClick={()=>{setSelectedTrainId("");setSelectedEdgeId("")}}>CLEAR SELECTION</button></div>}

   {tab==="overview"&&<>
    <MetricsBar clock={state.clock} totalDelay={state.total_delay} counts={state.counts} onTimePct={state.on_time_pct} routing={state.routing}/>
    <section className="control-grid">
     <NetworkView stations={state.stations} edges={state.edges} trains={state.trains} platformOccupancy={state.platform_occupancy} junctionSignal={state.junction_signal} disaster={state.disaster} selectedTrainId={selectedTrainId} onSelectTrain={setSelectedTrainId} selectedEdgeId={selectedEdgeId} onSelectEdge={setSelectedEdgeId}/>
     <div className="side-stack">
      <PunctualityGauge value={state.on_time_pct} sampleSize={state.completed_arrivals ?? 0}/>
      <RoutingPanel routing={state.routing} optimizationOn={state.optimization_on}/>
      <EventLog events={state.events}/>
     </div>
    </section>
   </>}

   {tab==="dispatch"&&<>
    <DispatcherPanel trains={state.trains} stations={state.stations} edges={state.edges} disaster={state.disaster} selectedTrainId={selectedTrainId} selectedEdgeId={selectedEdgeId} onSelectTrain={setSelectedTrainId} onSelectEdge={setSelectedEdgeId}/>
    <TrainTable trains={state.trains}/>
   </>}

   {tab==="freight"&&<section className="bottom-grid"><FreightOrderForm stations={state.stations}/><WhatIfPanel edges={state.edges}/></section>}

   <footer><span>RAIL-TWIN CONTROL SYSTEM v4.0</span><span>SIMULATION STATE · {state.tick_count ?? "LIVE"}</span><span>NOT FOR REAL-WORLD TRAIN MOVEMENT</span></footer>
  </main>
 </div>
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
}
