import { useState } from "react";
import { PackagePlus } from "lucide-react";
import { api } from "../api";

export default function FreightOrderForm({ stations = [] }) {
  const STATION_OPTIONS = stations.length ? stations : [{ id: "A", name: "North Yard" }, { id: "E", name: "City Center" }];
  const [origin, setOrigin] = useState(STATION_OPTIONS[0]?.id || "A");
  const [destination, setDestination] = useState(STATION_OPTIONS[STATION_OPTIONS.length - 1]?.id || "E");
  const [cargo, setCargo] = useState("Steel");
  const [quantity, setQuantity] = useState(500);
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState(null);
  const [ok, setOk] = useState(true);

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
            {message}
          </div>
        )}
      </div>
    </div>
  );
}

function Field({ label, value, onChange, type = "text" }) {
  return (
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
    </label>
  );
}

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
        {options.map((o) => <option key={o.id} value={o.id}>{o.id} · {o.name}</option>)}
      </select>
    </label>
  );
}
