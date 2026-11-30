import { useEffect, useState } from "react";
import { api } from "../api";
import StationPicker from "../components/StationPicker";
import WhatIf from "./WhatIf";
import { edgeName, stationName } from "../lib/network";

export default function Plan({ topo, meta, act, pick, draft, setDraft }) {
  const cargoOptions = meta?.recommended_cargo?.length ? meta.recommended_cargo : ["Steel", "Grain", "Coal"];
  const [cargo, setCargo] = useState(cargoOptions[0]);
  const [quantity, setQuantity] = useState(150);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (!cargoOptions.includes(cargo)) setCargo(cargoOptions[0]); }, [cargoOptions, cargo]);

  const demoEdge = topo?.edgeById.get(meta?.default_disaster_edge);
  const ready = draft.origin && draft.destination && draft.origin !== draft.destination && quantity > 0;

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    const r = await act(
      () => api.freightOrder(draft.origin, draft.destination, cargo, Number(quantity)),
      (res) => res.split
        ? `Booked ${res.train_ids.length} freight trains from ${stationName(topo, draft.origin)} to ${stationName(topo, draft.destination)}.`
        : `Booked freight train ${res.train_id} from ${stationName(topo, draft.origin)} to ${stationName(topo, draft.destination)}.`,
    );
    setBusy(false);
    const id = r?.train_id || r?.train_ids?.[0];
    if (id) pick({ type: "train", id });
  };

  return (
    <div className="plan">
      <section className="block">
        <h2 className="panel-title">Book a freight train</h2>
        <p className="muted">The train is routed over the live network, avoiding blocked sections, and can use freight corridors.</p>
        <form onSubmit={submit} className="form">
          <StationPicker id="fo-origin" topo={topo} label="From" value={draft.origin} onChange={(id) => setDraft((d) => ({ ...d, origin: id }))} />
          <StationPicker id="fo-dest" topo={topo} label="To" value={draft.destination} onChange={(id) => setDraft((d) => ({ ...d, destination: id }))} />
          <div className="field-row">
            <div className="field">
              <label htmlFor="fo-cargo">Cargo</label>
              <select id="fo-cargo" value={cargo} onChange={(e) => setCargo(e.target.value)}>
                {cargoOptions.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="fo-qty">Tonnes</label>
              <input id="fo-qty" type="number" min="10" max="2000" step="10" value={quantity} onChange={(e) => setQuantity(e.target.value)} />
            </div>
          </div>
          <p className="muted">Sections are rated for about 210 t per track; a bigger order is split across several trains.</p>
          {draft.origin && draft.origin === draft.destination && <p className="field-error">Choose two different stations.</p>}
          <button type="submit" className="btn btn-primary" disabled={!ready || busy}>
            {busy ? "Booking…" : "Book freight train"}
          </button>
        </form>
      </section>

      {demoEdge && (
        <section className="block">
          <h2 className="panel-title">Test a closure</h2>
          <p className="muted">
            Section: <b>{edgeName(topo, demoEdge)}</b>. Select any other section on the map to test that one instead.
          </p>
          <WhatIf edgeId={demoEdge.id} act={act} />
        </section>
      )}
    </div>
  );
}
