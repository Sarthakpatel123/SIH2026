import { useState } from "react";
import { api } from "../api";
import WhatIf from "./WhatIf";
import {
  closedMessage, edgeName, fmtDuration, fmtKm, fmtNum, incidentLabel, incidentTiming, reliefFor, reliefStatus,
  stationName,
} from "../lib/network";

/** One line of a double line out of use: the other is worked both ways, one train at a time. */
function singleLineWorking(edge) {
  return edge.capacity >= 2 && Math.floor(edge.capacity / 2) <= 1;
}

export default function TrackDetail({ edge, topo, live, act, pick }) {
  const [duration, setDuration] = useState(42);
  const [lines, setLines] = useState("both");
  const liveEdge = (live?.edges_live || []).find((e) => e.id === edge.id);
  const incident = (live?.disasters || []).find((d) => d.active && d.edge_id === edge.id);
  const trains = live?.trains || [];
  const occupants = (liveEdge?.occupied_by || []).map((id) => trains.find((t) => t.id === id)).filter(Boolean);
  const LINES = ["Single line", "Single line", "Double line", "Triple line", "Quadruple line"];
  const kind = edge.freight_only ? "Dedicated freight corridor" : LINES[Math.min(4, Math.max(1, edge.capacity))];
  const name = edgeName(topo, edge);
  const restricted = incident?.incident_type === "speed_restriction";
  const toward = incident?.toward || "";
  const away = toward ? (toward === edge.to_id ? edge.from_id : edge.to_id) : "";
  const relief = incident && !restricted ? reliefFor(trains, edge.id) : null;
  const now = live?.sim_time;
  const lineName = (id) => `the line towards ${stationName(topo, id)}`;
  const scope = lines === "both" ? "" : ` (${lineName(lines)} only)`;

  let status = "Clear for traffic.";
  if (incident && restricted) {
    status = `${incidentLabel(incident, topo)}, ${incidentTiming(incident, now)}. Trains keep running, more slowly, until you lift it.`;
  } else if (incident && toward) {
    const how = singleLineWorking(edge)
      ? `take the other line one at a time, in turn with trains towards ${stationName(topo, away)}`
      : "use the remaining line";
    status = `${incident.incident_type === "flood" ? "Flooded" : "Failed"}: ${lineName(toward)}, `
      + `${incidentTiming(incident, now)}. Trains towards ${stationName(topo, away)} run as usual; `
      + `trains towards ${stationName(topo, toward)} ${how}. It stays out of use until you restore it.`;
  } else if (incident) {
    status = `${incident.incident_type === "flood" ? "Flooded" : "Track failure"} on all lines, `
      + `${incidentTiming(incident, now)}. Closed until you reopen it.`;
  }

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

      <p className={`status-line ${!incident ? "is-clear" : restricted ? "is-caution" : "is-danger"}`}>{status}</p>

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
        {toward && (
          <>
            <dt>Lines</dt>
            <dd>
              {singleLineWorking(edge)
                ? `Towards ${stationName(topo, toward)}: out of use. Towards ${stationName(topo, away)}: in use both ways, one train at a time.`
                : `Towards ${stationName(topo, toward)}: one of its ${Math.floor(edge.capacity / 2)} lines out of use. `
                  + `Towards ${stationName(topo, away)}: in use.`}
            </dd>
          </>
        )}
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
            onClick={() => act(() => api.trackControl(edge.id, "clear"),
              restricted ? `Lifted the speed limit on ${name}.` : toward ? `Restored ${lineName(toward)} on ${name}.` : `Reopened ${name}.`)}>
            {restricted ? "Lift speed limit" : toward ? "Restore the line" : "Reopen section"}
          </button>
        </div>
      ) : (
        <>
          {edge.capacity >= 2 && (
            <div className="field">
              <label htmlFor={`lines-${edge.id}`}>Lines</label>
              <select id={`lines-${edge.id}`} value={lines} onChange={(e) => setLines(e.target.value)}>
                <option value="both">All lines</option>
                <option value={edge.to_id}>Only {lineName(edge.to_id)}</option>
                <option value={edge.from_id}>Only {lineName(edge.from_id)}</option>
              </select>
            </div>
          )}
          <div className="field">
            <label htmlFor={`dur-${edge.id}`}>Expected to last</label>
            <select id={`dur-${edge.id}`} value={duration} onChange={(e) => setDuration(Number(e.target.value))}>
              {[20, 42, 60, 120, 240].map((m) => <option key={m} value={m}>{fmtDuration(m)}</option>)}
            </select>
          </div>
          <div className="actions">
            <button type="button" className="btn btn-danger-solid"
              onClick={() => act(() => api.trackControl(edge.id, "flood", duration, null, lines === "both" ? null : lines),
                closedMessage(topo, `Flooded ${name}${scope}.`))}>
              {lines === "both" ? "Flood section" : "Flood this line"}
            </button>
            <button type="button" className="btn btn-danger"
              onClick={() => act(() => api.trackControl(edge.id, "track_failure", duration, null, lines === "both" ? null : lines),
                closedMessage(topo, `Track failure on ${name}${scope}.`))}>
              {lines === "both" ? "Fail section" : "Fail this line"}
            </button>
          </div>
          <p className="muted">
            {lines !== "both" && singleLineWorking(edge)
              ? "Trains on the other line keep running; trains for this one cross over and take turns on the other. "
              : ""}
            It stays closed until you reopen it. Closing it sends a relief train from the nearest terminal, which works
            there until it reopens.
          </p>
          <p className="muted">Or keep it open at a lower speed, as for fog, heavy rain or track work:</p>
          <div className="actions">
            {[30, 60].map((kmh) => (
              <button key={kmh} type="button" className="btn"
                onClick={() => act(() => api.trackControl(edge.id, "restrict", duration, kmh), `${name} limited to ${kmh} km/h until you lift it.`)}>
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
