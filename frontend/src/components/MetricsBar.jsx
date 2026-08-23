function Metric({ label, value, detail, tone="" }) {
  return <div className="metric">
    <div className="metric-label">{label}</div>
    <div className={`metric-value ${tone}`}>{value}</div>
    {detail && <div className="metric-detail">{detail}</div>}
  </div>;
}

export default function MetricsBar({ clock, totalDelay, counts = {}, onTimePct = null, routing = {} }) {
  const punctuality = onTimePct == null ? "N/A" : `${Number(onTimePct).toFixed(0)}%`;
  const active = (counts.running||0)+(counts.waiting||0)+(counts.dwelling||0)+(counts.returning||0)+(counts.held||0);
  const efficiency = routing.efficiency_pct == null ? "N/A" : `${Number(routing.efficiency_pct).toFixed(0)}%`;
  return <div className="metrics-board">
    <Metric label="NETWORK TIME" value={clock} detail="LOCAL SIM TIME" tone="clock" />
    <Metric label="ACTIVE TRAINS" value={active} detail={`${counts.running||0} RUNNING · ${counts.held||0} HELD`} tone="blue" />
    <Metric label="AVAILABLE" value={counts.available||0} detail="READY FOR ASSIGNMENT" tone="green" />
    <Metric label="WORKINGS COMPLETED" value={routing.completed_workings||0} detail="TURNAROUNDS / RE-SERVICES" tone="blue" />
    <Metric label="BLOCKED TRACKS" value={routing.blocked_tracks||0} detail={`${routing.affected_trains?.length||0} TRAINS AFFECTED`} tone={routing.blocked_tracks ? "red" : "green"} />
    <Metric label="ROUTING EFFICIENCY" value={efficiency} detail={`${routing.route_requests||0} ROUTE DECISIONS`} tone={routing.efficiency_pct == null ? "" : routing.efficiency_pct < 85 ? "red" : routing.efficiency_pct < 95 ? "amber" : "green"} />
    <Metric label="REROUTED" value={routing.successful_reroutes||0} detail={`${routing.failed_reroutes||0} FAILED`} tone="amber" />
    <Metric label="ON-TIME" value={punctuality} detail={onTimePct == null ? "NO COMPLETED ARRIVALS" : "COMPLETED SERVICES"} tone={onTimePct == null ? "" : (onTimePct < 85 ? "red" : onTimePct < 95 ? "amber" : "green")} />
  </div>;
}
