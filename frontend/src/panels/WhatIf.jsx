import { useState } from "react";
import { api } from "../api";
import { fmtDuration } from "../lib/network";

/** Forecasts a section closure twice -- trains hold vs auto-routing -- on a fork of the live state. */
export default function WhatIf({ edgeId, act }) {
  const [duration, setDuration] = useState(42);
  const [horizon, setHorizon] = useState(120);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    setResult(null);
    const r = await act(() => api.whatIf(edgeId, duration, horizon));
    setBusy(false);
    if (r && r !== true) setResult(r);
  };

  const naive = result?.naive_total_delay_min ?? 0;
  const optimized = result?.optimized_total_delay_min ?? 0;
  const max = Math.max(naive, optimized, 1);

  return (
    <div className="whatif">
      <p className="muted">
        Runs the next {horizon} minutes twice on a copy of the live network, once with trains holding until the section
        reopens and once with auto-routing. The live simulation is not touched.
      </p>
      <div className="field-row">
        <div className="field">
          <label htmlFor={`wi-dur-${edgeId}`}>Closed for</label>
          <select id={`wi-dur-${edgeId}`} value={duration} onChange={(e) => setDuration(Number(e.target.value))}>
            {[20, 42, 60, 120, 240].map((m) => <option key={m} value={m}>{fmtDuration(m)}</option>)}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`wi-hor-${edgeId}`}>Forecast</label>
          <select id={`wi-hor-${edgeId}`} value={horizon} onChange={(e) => setHorizon(Number(e.target.value))}>
            {[60, 120, 240, 480].map((m) => <option key={m} value={m}>{fmtDuration(m)}</option>)}
          </select>
        </div>
      </div>
      <button type="button" className="btn" onClick={run} disabled={busy || !edgeId}>
        {busy ? "Forecasting both outcomes…" : "Compare outcomes"}
      </button>
      {result && (
        <div className="compare" aria-live="polite">
          <div className="bar-row">
            <span>Trains hold</span>
            <span className="bar"><i style={{ width: `${(naive / max) * 100}%` }} className="bar-hold" /></span>
            <b>{fmtDuration(naive)}</b>
          </div>
          <div className="bar-row">
            <span>Auto-routing</span>
            <span className="bar"><i style={{ width: `${(optimized / max) * 100}%` }} className="bar-route" /></span>
            <b>{fmtDuration(optimized)}</b>
          </div>
          <p>
            {result.delay_saved_min > 0
              ? `Rerouting cuts total delay by ${fmtDuration(result.delay_saved_min)} (${result.delay_saved_pct}%).`
              : "No train needs this section inside the forecast window, so rerouting makes no difference here."}
          </p>
        </div>
      )}
    </div>
  );
}
