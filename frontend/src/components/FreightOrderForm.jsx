<<<<<<< HEAD
import { useState, useEffect } from "react";
import { PackagePlus } from "lucide-react";
import { api } from "../api";

export default function FreightOrderForm({ stations = [], cargoOptions = [] }) {
  const STATION_OPTIONS = stations.length ? stations : [{ id: "A", name: "North Yard" }, { id: "E", name: "City Center" }];
  const DEFAULT_CARGO = cargoOptions.length ? cargoOptions[0] : "Steel";
  const [origin, setOrigin] = useState(STATION_OPTIONS[0]?.id || "A");
  const [destination, setDestination] = useState(STATION_OPTIONS[STATION_OPTIONS.length - 1]?.id || "E");
  const [cargo, setCargo] = useState(DEFAULT_CARGO);
=======
import { useState } from "react";
import { PackagePlus } from "lucide-react";
import { api } from "../api";

export default function FreightOrderForm({ stations = [] }) {
  const STATION_OPTIONS = stations.length ? stations : [{ id: "A", name: "North Yard" }, { id: "E", name: "City Center" }];
  const [origin, setOrigin] = useState(STATION_OPTIONS[0]?.id || "A");
  const [destination, setDestination] = useState(STATION_OPTIONS[STATION_OPTIONS.length - 1]?.id || "E");
  const [cargo, setCargo] = useState("Steel");
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
  const [quantity, setQuantity] = useState(500);
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState(null);
  const [ok, setOk] = useState(true);

<<<<<<< HEAD
  useEffect(() => {
    if (stations.length > 0) {
      if (!stations.some(s => s.id === origin)) setOrigin(stations[0].id);
      if (!stations.some(s => s.id === destination) || destination === stations[0]?.id) {
        setDestination(stations[stations.length - 1]?.id || stations[0].id);
      }
    }
  }, [stations]);

  useEffect(() => {
    if (cargoOptions.length > 0 && !cargoOptions.includes(cargo)) setCargo(cargoOptions[0]);
  }, [cargoOptions]);

=======
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
  const submit = async () => {
    if (origin === destination) return;
    setSubmitting(true);
    setMessage(null);
    try {
      const res = await api.freightOrder(origin, destination, cargo, Number(quantity));
      if (res.ok === false) {
        setOk(false);
        setMessage(res.error || "Order rejected.");
      } else {
        setOk(true);
        setMessage(
          res.split
            ? `Exceeds route tonnage limit as one train — split into ${res.train_ids.length} workings (${res.train_ids.join(", ")}).`
            : `Scheduled as ${res.train_id} — see it on the network map.`
        );
      }
    } catch (e) {
      setOk(false);
      setMessage(e.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
<<<<<<< HEAD
    <div className="card freight-card">
      <div className="panel-head freight-head">
        <div className="freight-title-wrap">
          <div className="freight-icon"><PackagePlus size={15} /></div>
          <div><div className="section-kicker">FREIGHT DESK</div><h3>New freight order</h3></div>
        </div>
        <span className="freight-badge">CARGO</span>
      </div>
      <div className="freight-body">
        <div className="freight-route-grid">
          <Select label="Origin Hub" value={origin} onChange={setOrigin} options={STATION_OPTIONS} tone="origin" />
          <Select label="Destination Hub" value={destination} onChange={setDestination} options={STATION_OPTIONS} tone="destination" />
        </div>
        <div className="freight-cargo-grid">
          {cargoOptions.length > 0 ? (
            <label className="field-block cargo-field">
              <span>COMMODITY / CARGO</span>
              <select className="freight-select" value={cargo} onChange={(e) => setCargo(e.target.value)}>
                {cargoOptions.map((c, i) => <option key={i} value={c}>{c}</option>)}
              </select>
            </label>
          ) : <Field label="Cargo" value={cargo} onChange={setCargo} />}
          <Field label="Quantity (t)" value={quantity} onChange={setQuantity} type="number" />
        </div>
        <div className="freight-note">
          Orders are checked against each track's tonnage ceiling before dispatch — if the shortest route can't carry
          the full quantity, it's automatically rerouted or split into multiple workings; if nothing can carry it, the order is rejected.
        </div>
        <button className="freight-submit" onClick={submit} disabled={submitting || origin === destination}>
          {submitting ? "PLACING ORDER…" : "PLACE ORDER"}
        </button>
        {message && (
          <div className={`freight-message ${ok ? "success" : "error"}`}>
=======
    <div className="card" style={{ padding: 0 }}>
      <div className="panel-head">
        <div>
          <div className="section-kicker">FREIGHT DESK</div>
          <h3>New freight order</h3>
        </div>
        <PackagePlus size={15} color="var(--amber)" />
      </div>
      <div style={{ padding: "10px 12px" }}>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginBottom: 8 }}>
          <Select label="Origin" value={origin} onChange={setOrigin} options={STATION_OPTIONS} />
          <Select label="Destination" value={destination} onChange={setDestination} options={STATION_OPTIONS} />
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: 8, marginBottom: 10 }}>
          <Field label="Cargo" value={cargo} onChange={setCargo} />
          <Field label="Quantity (t)" value={quantity} onChange={setQuantity} type="number" />
        </div>
        <div style={{ fontSize: 9.5, fontFamily: '"IBM Plex Mono"', color: "var(--muted)", marginBottom: 10, lineHeight: 1.5 }}>
          Orders are checked against each track's tonnage ceiling before dispatch — if the shortest route can't carry
          the full quantity, it's automatically rerouted or split into multiple workings; if nothing can carry it, the order is rejected.
        </div>
        <button className="route-apply" style={{ width: "100%" }} onClick={submit} disabled={submitting || origin === destination}>
          {submitting ? "PLACING ORDER…" : "PLACE ORDER"}
        </button>
        {message && (
          <div style={{ marginTop: 8, fontSize: 10.5, fontFamily: '"IBM Plex Mono"', color: ok ? "var(--green)" : "var(--red)" }}>
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
            {message}
          </div>
        )}
      </div>
    </div>
  );
}

function Field({ label, value, onChange, type = "text" }) {
  return (
<<<<<<< HEAD
    <label className="field-block">
      <span>{label.toUpperCase()}</span>
      <input className="freight-input" type={type} value={value} onChange={(e) => onChange(e.target.value)} />
=======
    <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <span style={{ fontSize: 9, fontFamily: '"IBM Plex Mono"', color: "var(--muted)", letterSpacing: "0.05em" }}>{label.toUpperCase()}</span>
      <input
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        style={{
          height: 31, background: "#111820", border: "1px solid var(--line)", borderRadius: 0,
          color: "var(--text)", padding: "0 8px", fontFamily: '"IBM Plex Mono"', fontSize: 11, outline: "none",
        }}
      />
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
    </label>
  );
}

<<<<<<< HEAD
function Select({ label, value, onChange, options, tone = "" }) {
  return (
    <label className={`field-block route-field ${tone}`}>
      <span>{label.toUpperCase()}</span>
      <select className="freight-select" value={value} onChange={(e) => onChange(e.target.value)}>
=======
function Select({ label, value, onChange, options }) {
  return (
    <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <span style={{ fontSize: 9, fontFamily: '"IBM Plex Mono"', color: "var(--muted)", letterSpacing: "0.05em" }}>{label.toUpperCase()}</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        style={{
          height: 31, background: "#111820", border: "1px solid var(--line)", borderRadius: 0,
          color: "var(--text)", padding: "0 8px", fontFamily: '"IBM Plex Mono"', fontSize: 11,
        }}
      >
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
        {options.map((o) => <option key={o.id} value={o.id}>{o.id} · {o.name}</option>)}
      </select>
    </label>
  );
}
