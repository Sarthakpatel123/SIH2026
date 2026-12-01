import { useState } from "react";
import { api } from "../api";
import WhatIf from "./WhatIf";
import {
  CLOSURE_WAIT_MIN, DURATIONS, closedMessage, edgeName, fmtDuration, fmtKm, fmtNum, incidentLabel, incidentTiming,
  reliefFor, reliefStatus, reopenKnown, stationName,
} from "../lib/network";

export default function TrackDetail({ edge, topo, live, act, pick }) {
  // Expected time in minutes, or "" when nobody knows how long it will take.
  const [duration, setDuration] = useState("");
  const liveEdge = (live?.edges_live || []).find((e) => e.id === edge.id);
  const incident = (live?.disasters || []).find((d) => d.active && d.edge_id === edge.id && !d.shadow_of);
  // Closed only because it runs on the same track as a closed section.
  const sharedWith = !incident && (live?.disasters || []).find((d) => d.active && d.edge_id === edge.id && d.shadow_of);
  const sharedEdge = sharedWith ? topo.edgeById.get(sharedWith.shadow_of) : null;
  const trains = live?.trains || [];
  const occupants = (liveEdge?.occupied_by || []).map((id) => trains.find((t) => t.id === id)).filter(Boolean);
  const LINES = ["Single line", "Single line", "Double line", "Triple line", "Quadruple line"];
  const kind = edge.freight_only ? "Dedicated freight corridor" : LINES[Math.min(4, Math.max(1, edge.capacity))];
  const name = edgeName(topo, edge);
  const restricted = incident?.incident_type === "speed_restriction";
  const relief = incident && !restricted ? reliefFor(trains, edge.id) : null;
  const now = live?.sim_time;
  const minutes = duration === "" ? null : Number(duration);

  let status = "Clear for traffic.";
  if (sharedWith) {
    status = `Closed with ${sharedEdge ? edgeName(topo, sharedEdge) : "a closed section"}: it runs on the same track `
      + "there, so no train may use it until that section reopens.";
  } else if (incident && restricted) {
    status = `${incidentLabel(incident)}, ${incidentTiming(incident, now)}. Trains keep running, more slowly, until you lift it.`;
  } else if (incident) {
    const what = incident.incident_type === "flood" ? "Flooded" : "Track failure";
    const trainsDo = reopenKnown(incident, now)
      ? "Trains wait for it where that is quicker than another route."
      : `Trains heading for it take another route; a train at either end waits up to ${CLOSURE_WAIT_MIN} min, `
        + "then turns back or goes round.";
    status = `${what}, closed in both directions, ${incidentTiming(incident, now)}. ${trainsDo} Closed until you reopen it.`;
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

      <p className={`status-line ${sharedWith ? "is-danger" : !incident ? "is-clear" : restricted ? "is-caution" : "is-danger"}`}>{status}</p>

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
      {sharedWith ? (
        <div className="actions">
          <button type="button" className="btn" onClick={() => pick({ type: "edge", id: sharedWith.shadow_of })}>
            Go to the closed section
          </button>
        </div>
      ) : incident ? (
        <div className="actions">
          <button type="button" className="btn btn-clear"
            onClick={() => act(() => api.trackControl(edge.id, "clear"),
              restricted ? `Lifted the speed limit on ${name}.` : `Reopened ${name}.`)}>
            {restricted ? "Lift speed limit" : "Reopen section"}
          </button>
        </div>
      ) : (
        <>
          <div className="field">
            <label htmlFor={`dur-${edge.id}`}>Expected to last</label>
            <select id={`dur-${edge.id}`} value={duration} onChange={(e) => setDuration(e.target.value)}>
              <option value="">Not known</option>
              {DURATIONS.map((m) => <option key={m} value={m}>{fmtDuration(m)}</option>)}
            </select>
          </div>
          <div className="actions">
            <button type="button" className="btn btn-danger-solid"
              onClick={() => act(() => api.trackControl(edge.id, "flood", minutes),
                closedMessage(topo, `Flooded ${name}, both directions.`))}>
              Flood section
            </button>
            <button type="button" className="btn btn-danger"
              onClick={() => act(() => api.trackControl(edge.id, "track_failure", minutes),
                closedMessage(topo, `Track failure on ${name}, both directions.`))}>
              Fail section
            </button>
          </div>
          <p className="muted">
            Closing it closes every line in both directions until you reopen it.{" "}
            {minutes === null
              ? `With no known reopening time, trains heading for it take another route at once, and a train already `
                + `at either end waits up to ${CLOSURE_WAIT_MIN} min, then turns back or goes round.`
              : "Trains wait for it where that is quicker than another route; once the expected time has passed, they go round."}
            {" "}A relief train comes from the nearest terminal and works there until it reopens.
          </p>
          <p className="muted">Or keep it open at a lower speed, as for fog, heavy rain or track work:</p>
          <div className="actions">
            {[30, 60].map((kmh) => (
              <button key={kmh} type="button" className="btn"
                onClick={() => act(() => api.trackControl(edge.id, "restrict", minutes, kmh), `${name} limited to ${kmh} km/h until you lift it.`)}>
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
