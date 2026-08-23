import { PauseCircle, PlayCircle, Route, Wrench } from "lucide-react";
import { useState, useEffect } from "react";
import { api } from "../api";

<<<<<<< HEAD
export default function DispatcherPanel({ trains = [], stations = [], edges = [], disaster = {}, disasters = [], selectedTrainId = "", selectedEdgeId = "", onSelectTrain, onSelectEdge }) {
=======
export default function DispatcherPanel({ trains = [], stations = [], edges = [], disaster = {}, selectedTrainId = "", selectedEdgeId = "", onSelectTrain, onSelectEdge }) {
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
  const [selected, setSelected] = useState(selectedTrainId);
  const [destination, setDestination] = useState("");
  const [via, setVia] = useState("");
  const [message, setMessage] = useState("");
  const [trackAction, setTrackAction] = useState("flood");
<<<<<<< HEAD
  const [selectedEdgeIds, setSelectedEdgeIds] = useState([]);
  const selectedTrain = trains.find(t => t.id === selected);
  const selectedEdge = edges.find(e => e.id === selectedEdgeId);

  const toggleEdgeSelection = (id) => {
    setSelectedEdgeIds(prev => prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]);
    setMessage("");
  };

=======
  const selectedTrain = trains.find(t => t.id === selected);
  const selectedEdge = edges.find(e => e.id === selectedEdgeId);

>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
  useEffect(()=>{ if(selectedTrainId) setSelected(selectedTrainId); },[selectedTrainId]);
  useEffect(()=>{
    if(selectedTrain && !destination) setDestination(selectedTrain.route[selectedTrain.route.length-1] || "");
  },[selectedTrain, destination]);

  const applyRoute = async () => {
    if (!selected || !destination) return;
    try {
      const result = await api.changeRoute(selected, destination, via ? via.split(",").map(x=>x.trim()).filter(Boolean) : []);
      setMessage(result.ok ? `ROUTE SET · ${result.route.join(" → ")}` : result.error);
    } catch(e){ setMessage(e.message); }
  };
  const applyTrack = async () => {
<<<<<<< HEAD
    // Multiple tracks can be actioned together, e.g. two track failures at once.
    const ids = selectedEdgeIds.length ? selectedEdgeIds : (selectedEdgeId ? [selectedEdgeId] : []);
    if(!ids.length) return;
    try{
      const result = ids.length > 1
        ? await api.trackControlMulti(ids, trackAction, 42)
        : await api.trackControl(ids[0], trackAction, 42);
      if (ids.length > 1) {
        const failed = (result.results || []).filter(r => !r.ok);
        setMessage(result.ok
          ? `${ids.join(", ")} · ${trackAction.toUpperCase()} APPLIED TO ${ids.length} TRACKS`
          : `${failed.length}/${ids.length} FAILED: ${failed.map(f => f.error).join("; ")}`);
      } else {
        setMessage(result.ok ? `${ids[0]} · ${trackAction.toUpperCase()} APPLIED` : result.error);
      }
      setSelectedEdgeIds([]);
=======
    if(!selectedEdgeId) return;
    try{
      const result=await api.trackControl(selectedEdgeId, trackAction, 42);
      setMessage(result.ok ? `${selectedEdgeId} · ${trackAction.toUpperCase()} APPLIED` : result.error);
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
    }catch(e){setMessage(e.message);}
  };

  const visible = trains.filter(t=>t.started && t.status!=="available");
  return <div className="card dispatcher">
    <div className="panel-head"><div><div className="section-kicker">SIGNALLER / DISPATCHER</div><h3>Manual authority</h3></div><span className="status-chip neutral">HUMAN-IN-THE-LOOP</span></div>
<<<<<<< HEAD
    <div className="manual-tabs-label train-section"><span className="section-dot" /> TRAIN CONTROL <small>ROUTING AUTHORITY</small></div>
=======
    <div className="manual-tabs-label">TRAIN CONTROL</div>
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
    <div className="route-control">
      <div className="route-form-row">
        <select value={selected} onChange={e=>{setSelected(e.target.value);onSelectTrain?.(e.target.value);setMessage("");setDestination("");}}>
          <option value="">SELECT TRAIN</option>{trains.map(t=><option key={t.id} value={t.id}>{t.service_id || t.id} · {t.type.toUpperCase()}</option>)}
        </select>
        <select value={destination} onChange={e=>setDestination(e.target.value)}>
          <option value="">DESTINATION</option>{stations.map(s=><option key={s.id} value={s.id}>{s.id} · {s.name}</option>)}
        </select>
      </div>
      <input value={via} onChange={e=>setVia(e.target.value)} placeholder="Optional via nodes: B, K" />
      <button className="route-apply" onClick={applyRoute} disabled={!selected || !destination}><Route size={13}/> CHANGE ROUTE</button>
      {selectedTrain && <div className="mini-status">{selectedTrain.service_id||selectedTrain.id} · {selectedTrain.status.toUpperCase()} · click it on the map for full detail</div>}
      {message && <div className="route-message">{message}</div>}
    </div>
<<<<<<< HEAD
    <div className="manual-tabs-label infra-section"><span className="section-dot" /> INFRASTRUCTURE CONTROL <small>TRACK AUTHORITY</small></div>
    <div className="track-control">
      <div className="action-group-label">TRACK TARGET(S) <small>· select one or more to fail together</small></div>
      <div className="track-multi-select">
        {edges.map(e=>{
          const checked = selectedEdgeIds.includes(e.id);
          return <label key={e.id} className={`track-check-row ${checked?"checked":""} ${e.blocked?"is-blocked":""}`}>
            <input type="checkbox" checked={checked} onChange={()=>toggleEdgeSelection(e.id)} />
            <span>{e.id} · {e.from_id} ↔ {e.to_id}</span>
            {e.blocked && <span className="track-check-badge">{e.incident_type==="track_failure"?"FAILURE":"BLOCKED"}</span>}
          </label>;
        })}
      </div>
      <select className="action-select" value={trackAction} onChange={e=>setTrackAction(e.target.value)}>
        <option value="flood">SIMULATE FLOOD</option><option value="track_failure">SIMULATE FAILURE</option><option value="block">BLOCK TRACK</option><option value="clear">CLEAR TRACK</option>
      </select>
      <button className="route-apply" onClick={applyTrack} disabled={!selectedEdgeIds.length && !selectedEdgeId}>
        <Wrench size={13}/> APPLY TO {selectedEdgeIds.length || (selectedEdgeId?1:0)} TRACK{(selectedEdgeIds.length||(selectedEdgeId?1:0))===1?"":"S"}
      </button>
      {selectedEdge && <div className={`track-status ${selectedEdge.blocked?"blocked":"clear"}`}>{selectedEdge.id} · {selectedEdge.blocked?"BLOCKED — ROUTING PROHIBITED":"CLEAR — SERVICE AVAILABLE"} · click it on the map for full detail</div>}
      {disasters.length > 0 && (
        <div className="active-incidents-list">
          <div className="action-group-label">ACTIVE INCIDENTS · {disasters.length}</div>
          {disasters.map(d => (
            <div key={d.edge_id} className="incident-row">
              <span>{d.edge_id} · {d.incident_type === "track_failure" ? "TRACK FAILURE" : "FLOOD"}</span>
            </div>
          ))}
        </div>
      )}
=======
    <div className="manual-tabs-label">INFRASTRUCTURE CONTROL</div>
    <div className="track-control">
      <select value={selectedEdgeId} onChange={e=>onSelectEdge?.(e.target.value)}><option value="">SELECT TRACK</option>{edges.map(e=><option key={e.id} value={e.id}>{e.id} · {e.from_id} ↔ {e.to_id}</option>)}</select>
      <select value={trackAction} onChange={e=>setTrackAction(e.target.value)}>
        <option value="flood">SIMULATE FLOOD</option><option value="track_failure">SIMULATE FAILURE</option><option value="block">BLOCK TRACK</option><option value="clear">CLEAR TRACK</option>
      </select>
      <button className="route-apply" onClick={applyTrack} disabled={!selectedEdgeId}><Wrench size={13}/> APPLY TRACK ACTION</button>
      {selectedEdge && <div className={`track-status ${selectedEdge.blocked?"blocked":"clear"}`}>{selectedEdge.id} · {selectedEdge.blocked?"BLOCKED — ROUTING PROHIBITED":"CLEAR — SERVICE AVAILABLE"} · click it on the map for full detail</div>}
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
    </div>
    <details className="dispatcher-list-wrap">
      <summary>ACTIVE SERVICES · {visible.length}</summary>
      <div className="dispatcher-list">
        {visible.map(t=>{const held=t.status==="held"||t.manual_hold; return <div className="dispatch-row" key={t.id} onClick={()=>{setSelected(t.id);onSelectTrain?.(t.id)}}>
          <div className="train-identity"><span className={`headcode ${t.type}`}>{t.service_id || t.id}</span><span className="dispatch-dest">{t.route[t.route.length-1]}</span></div>
          <button className={`hold-btn ${held?"release":""}`} onClick={e=>{e.stopPropagation();api.holdTrain(t.id,!held)}}>{held?<><PlayCircle size={14}/> RELEASE</>:<><PauseCircle size={14}/> HOLD</>}</button>
        </div>})}
      </div>
    </details>
  </div>;
}
