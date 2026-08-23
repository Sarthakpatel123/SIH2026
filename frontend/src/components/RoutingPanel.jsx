/* Known hazards are checked across the entire planned route; AUTO ROUTING diverts before a train reaches a blocked section, even when the safe route is longer. */
export default function RoutingPanel({ routing = {}, optimizationOn }) {
  const efficiency = routing.efficiency_pct;
  const total = routing.route_requests || 0;
  const safe = routing.safe_routes || 0;
  const failed = routing.failed_routes || 0;
  return <div className="card routing-card">
    <div className="panel-head">
      <div><div className="section-kicker">TRAIN ROUTING PERFORMANCE</div><h3>Routing efficiency</h3></div>
      <span className={`status-chip ${optimizationOn ? "good" : "neutral"}`}>{optimizationOn ? "AUTO ON" : "MANUAL"}</span>
    </div>
    <div className="routing-body">
      <div className="routing-ring" style={{"--pct": `${Math.max(0, Math.min(100, efficiency ?? 0))}%`}}>
        <div><strong>{efficiency == null ? "N/A" : `${Number(efficiency).toFixed(0)}%`}</strong><span>SAFE ROUTES</span></div>
      </div>
      <div className="routing-stats">
        <div><span>Route decisions</span><b>{total}</b></div>
        <div><span>Safe routes</span><b className="green-text">{safe}</b></div>
        <div><span>Failed routes</span><b className="red-text">{failed}</b></div>
        <div><span>Auto reroutes</span><b>{routing.successful_reroutes||0}</b></div>
        <div><span>Manual routes</span><b>{routing.manual_routes||0}</b></div>
      </div>
    </div>
    <div className="routing-note">AUTO ROUTING checks blocked infrastructure, live congestion, predicted delay and alternate paths. Trains waiting beyond 10 min trigger an automatic route re-evaluation.</div>
    {routing.affected_trains?.length > 0 && <div className="affected-box"><strong>ACTIVE INCIDENT</strong><span>{routing.affected_trains.join(", ")} affected by blocked track</span></div>}
    {routing.long_waits?.length > 0 && <div className="affected-box"><strong>LONG WAIT</strong><span>{routing.long_waits.map(x => `${x.service_id} ${Math.round(x.wait_min)}m (${x.reason})`).join(" · ")}</span></div>}
  </div>;
}
