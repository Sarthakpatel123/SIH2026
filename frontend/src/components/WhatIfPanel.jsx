import { useState, useEffect } from "react";
import { FlaskConical } from "lucide-react";
import { api } from "../api";

<<<<<<< HEAD
export default function WhatIfPanel({ edges = [], defaultEdgeId = "", serverName = "Sector Alpha" }) {
  const [edgeId, setEdgeId] = useState(defaultEdgeId || "");
=======
export default function WhatIfPanel({ edges = [] }) {
  const [edgeId, setEdgeId] = useState("");
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
  const [duration, setDuration] = useState(42);
  const [horizon, setHorizon] = useState(120);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
<<<<<<< HEAD
    if (!edgeId && (defaultEdgeId || edges.length)) setEdgeId(defaultEdgeId || edges[0].id);
  }, [edges, edgeId, defaultEdgeId]);
=======
    if (!edgeId && edges.length) setEdgeId(edges[0].id);
  }, [edges, edgeId]);
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16

  const run = async () => {
    if (!edgeId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.whatIf(edgeId, Number(duration), Number(horizon));
      setResult(res);
    } catch (e) {
      setError(String(e.message || e));
    } finally {
      setLoading(false);
    }
  };

  const selectedEdge = edges.find(e => e.id === edgeId);

  return (
    <div className="card" style={{ padding: 0 }}>
      <div className="panel-head">
        <div>
<<<<<<< HEAD
          <div className="section-kicker">SCENARIO PLANNER · {serverName.toUpperCase()}</div>
=======
          <div className="section-kicker">SCENARIO PLANNER</div>
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
          <h3>What-if: track incident comparison</h3>
        </div>
        <FlaskConical size={15} color="var(--blue)" />
      </div>
      <div style={{ padding: "10px 12px" }}>
        <div style={{ fontSize: 10.5, fontFamily: '"IBM Plex Mono"', color: "var(--muted)", marginBottom: 10, lineHeight: 1.6 }}>
          Forks the live state and simulates forward twice — once with the optimizer off (trains queue),
          once with it on (trains reroute) — without touching the running simulation.
        </div>

        <div className="route-form-row">
          <select value={edgeId} onChange={e => { setEdgeId(e.target.value); setResult(null); }}>
            <option value="">SELECT TRACK</option>
            {edges.map(e => <option key={e.id} value={e.id}>{e.id} · {e.from_id} ↔ {e.to_id}</option>)}
          </select>
          <select value={duration} onChange={e => { setDuration(e.target.value); setResult(null); }}>
            {[15, 30, 42, 60, 90].map(m => <option key={m} value={m}>{m} MIN BLOCK</option>)}
          </select>
        </div>
        <div className="route-form-row" style={{ marginBottom: 10 }}>
          <select value={horizon} onChange={e => { setHorizon(e.target.value); setResult(null); }}>
            {[60, 90, 120, 180, 240].map(m => <option key={m} value={m}>{m} MIN HORIZON</option>)}
          </select>
          <div style={{ display: "flex", alignItems: "center", fontSize: 8, fontFamily: '"IBM Plex Mono"', color: "var(--muted)", paddingLeft: 2 }}>
            {selectedEdge ? `${selectedEdge.capacity ?? 1} CAP · ${selectedEdge.freight_only ? "FREIGHT-ONLY" : "MIXED"}` : "—"}
          </div>
        </div>

        <button className="route-apply" style={{ width: "100%" }} onClick={run} disabled={loading || !edgeId}>
          {loading ? "RUNNING SCENARIOS…" : "RUN COMPARISON"}
        </button>

        {error && <div style={{ color: "var(--red)", fontSize: 10.5, fontFamily: '"IBM Plex Mono"', marginTop: 10 }}>{error}</div>}

        {result && (
          <div style={{ marginTop: 12, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
            <Stat label="NO REROUTING" value={`${result.naive_total_delay_min} min`} accent="var(--red)" />
            <Stat label="OPTIMIZER ON" value={`${result.optimized_total_delay_min} min`} accent="var(--green)" />
            <div style={{ gridColumn: "1 / -1" }}>
              <Stat
                label="NETWORK DELAY REDUCED"
                value={`${result.delay_saved_min} min (${result.delay_saved_pct}%)`}
                accent="var(--blue)"
              />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function Stat({ label, value, accent }) {
  return (
    <div style={{ padding: "8px 10px", background: "#0d1319", border: "1px solid var(--line)" }}>
      <div style={{ fontSize: 8.5, fontFamily: '"IBM Plex Mono"', color: "var(--muted)", letterSpacing: "0.05em" }}>{label}</div>
      <div style={{ fontSize: 17, fontFamily: '"Barlow Condensed"', fontWeight: 700, color: accent }}>{value}</div>
    </div>
  );
}
