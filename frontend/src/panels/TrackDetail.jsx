import { useState } from "react";
import { api } from "../api";
import WhatIf from "./WhatIf";
import {
  closedMessage, edgeName, fmtClock, fmtDuration, fmtKm, fmtNum, incidentLabel, reliefFor, reliefStatus, stationName,
} from "../lib/network";

export default function TrackDetail({ edge, topo, live, act, pick }) {
  const [duration, setDuration] = useState(42);
  const liveEdge = (live?.edges_live || []).find((e) => e.id === edge.id);
  const incident = (live?.disasters || []).find((d) => d.active && d.edge_id === edge.id);
  const trains = live?.trains || [];
  const occupants = (liveEdge?.occupied_by || []).map((id) => trains.find((t) => t.id === id)).filter(Boolean);
  const LINES = ["Single line", "Single line", "Double line", "Triple line", "Quadruple line"];
  const kind = edge.freight_only ? "Dedicated freight corridor" : LINES[Math.min(4, Math.max(1, edge.capacity))];
  const name = edgeName(topo, edge);
  const restricted = incident?.incident_type === "speed_restriction";
  const relief = incident && !restricted ? reliefFor(trains, edge.id) : null;

  return (
    <div className="detail">
      <header className="section-head">
        <h2 className="section-title">
          <button type="button" className="link-btn" onClick={() => pick({ type: "station", id: edge.from_id })}>{stationName(topo, edge.from_id)}</button>
          <span aria-hidden="true"> – </span>
          <button type="button" className="link-btn" onClick={() => pick({ type: "station", id: edge.to_id })}>{stationName(topo, edge.to_id)}</button>
        </h2>
        <p className="muted">{kind}, {fmtKm(edge.length)}</p>
      </header>

      <p className={`status-line ${!incident ? "is-clear" : restricted ? "is-caution" : "is-danger"}`}>
        {!incident
          ? "Clear for traffic."
          : restricted
            ? `${incidentLabel(incident)} until ${fmtClock(incident.clear_at)}. Trains keep running, more slowly.`
            : `${incident.incident_type === "flood" ? "Flooded" : "Track failure"}. Blocked until ${fmtClock(incident.clear_at)}.`}
      </p>

      <dl className="facts">
        <dt>Trains on it</dt>
        <dd>
          {occupants.length === 0 ? "None" : occupants.map((t, i) => (
            <span key={t.id}>
              {i > 0 && ", "}
              <button type="button" className="link-btn" onClick={() => pick({ type: "train", id: t.id })}>{t.service_id || t.id}</button>
            </span>
          ))}
        </dd>
        {incident && !restricted && (
          <>
            <dt>Relief train</dt>
            <dd>
              {relief ? (
                <>
                  <button type="button" className="link-btn" onClick={() => pick({ type: "train", id: relief.id })}>
                    {relief.service_id || relief.id}
                  </button>
                  {", "}{reliefStatus(relief, topo)}
                </>
              ) : "None can reach it while it is closed"}
            </dd>
          </>
        )}
        {edge.vmax > 0 && (<><dt>Line speed</dt><dd>{edge.vmax} km/h</dd></>)}
        <dt>Signalling</dt>
        <dd>
          {edge.capacity <= 1
            ? "One train at a time in either direction"
            : edge.auto_signal
              ? `Automatic: trains follow each other a block apart, ${Math.max(1, Math.floor(edge.capacity / 2))} track${edge.capacity >= 4 ? "s" : ""} each way`
              : `Absolute block: one train per track, ${Math.max(1, Math.floor(edge.capacity / 2))} track${edge.capacity >= 4 ? "s" : ""} each way`}
        </dd>
        {edge.max_load > 0 && (<><dt>Freight load</dt><dd>{fmtNum(liveEdge?.freight_load || 0)} of {fmtNum(edge.max_load)} t</dd></>)}
        {edge.geometry_source === "osm_gap_bridged" && (
          <><dt>Map data</dt><dd>Crosses a gap in OpenStreetMap that the network builder closed</dd></>
        )}
      </dl>

      <h3>Close or restrict this section</h3>
      {incident ? (
        <div className="actions">
          <button type="button" className="btn btn-clear"
            onClick={() => act(() => api.trackControl(edge.id, "clear"), restricted ? `Lifted the speed limit on ${name}.` : `Reopened ${name}.`)}>
            {restricted ? "Lift speed limit" : "Reopen section"}
          </button>
        </div>
      ) : (
        <>
          <div className="field">
            <label htmlFor={`dur-${edge.id}`}>For</label>
            <select id={`dur-${edge.id}`} value={duration} onChange={(e) => setDuration(Number(e.target.value))}>
              {[20, 42, 60, 120, 240].map((m) => <option key={m} value={m}>{fmtDuration(m)}</option>)}
            </select>
          </div>
          <div className="actions">
            <button type="button" className="btn btn-danger-solid"
              onClick={() => act(() => api.trackControl(edge.id, "flood", duration),
                closedMessage(topo, `Flooded ${name} for ${fmtDuration(duration)}.`))}>
              Flood section
            </button>
            <button type="button" className="btn btn-danger"
              onClick={() => act(() => api.trackControl(edge.id, "track_failure", duration),
                closedMessage(topo, `Track failure on ${name} for ${fmtDuration(duration)}.`))}>
              Fail section
            </button>
          </div>
          <p className="muted">Closing it sends a relief train from the nearest terminal. It works at the section until it reopens, then goes back.</p>
          <p className="muted">Or keep it open at a lower speed, as for fog, heavy rain or track work:</p>
          <div className="actions">
            {[30, 60].map((kmh) => (
              <button key={kmh} type="button" className="btn"
                onClick={() => act(() => api.trackControl(edge.id, "restrict", duration, kmh), `${name} limited to ${kmh} km/h for ${fmtDuration(duration)}.`)}>
                Limit to {kmh} km/h
              </button>
            ))}
          </div>
        </>
      )}

      <h3>What if it closes?</h3>
      <WhatIf edgeId={edge.id} act={act} />
    </div>
  );
}
