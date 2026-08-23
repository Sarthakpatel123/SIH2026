import { TrainFront, Package, Siren } from "lucide-react";
const typeColor = t => t==="emergency"?"purple":t==="passenger"?"blue":"amber";
const Icon = t => t==="freight"?Package:t==="emergency"?Siren:TrainFront;
const statusTone = s => ({held:"red",waiting:"amber",dwelling:"muted",arrived:"green",turning:"blue",stabled:"green",running:"blue",scheduled:"muted",returning:"blue",servicing:"amber",available:"green"}[s]||"muted");
export default function TrainTable({ trains=[] }) {
 return <div className="card table-card">
  <div className="panel-head"><div><div className="section-kicker">TRAIN DESCRIBER</div><h3>Fleet movements</h3></div><span className="status-chip neutral">{trains.length} SERVICES</span></div>
  <div className="table-scroll"><table className="train-table"><thead><tr><th>WORKING</th><th>UNIT</th><th>SERVICE</th><th>ROUTE</th><th>STATUS</th><th>SCHEDULED</th><th>ACTUAL</th><th>DELAY</th></tr></thead>
  <tbody>{trains.map(t=>{const I=Icon(t.type); return <tr key={t.id}>
   <td><span className={`headcode ${typeColor(t.type)}`}><I size={12}/>{t.service_id || t.id}</span></td><td className="service-type">{t.unit_id || t.id}</td>
   <td className="service-type">{t.type.toUpperCase()}{t.type==="freight" && t.quantity>0 && <span className="cargo-tag">{t.quantity}t {t.cargo}</span>}</td>
   <td className="route-cell">{t.route.join(" → ")}{t.rerouted&&<span className="reroute-tag">DIVERTED</span>}</td>
   <td><span className={`status-dot ${statusTone(t.status)}`}></span>{!t.started?"SCHEDULED":t.status.toUpperCase()}</td>
   <td>{t.scheduled_arrival ? `${Math.floor(t.scheduled_arrival/60)%24}:${String(Math.floor(t.scheduled_arrival)%60).padStart(2,"0")}`:"—"}</td>
   <td>{t.actual_arrival ? `${Math.floor(t.actual_arrival/60)%24}:${String(Math.floor(t.actual_arrival)%60).padStart(2,"0")}`:"—"}</td>
   <td className={t.delay>0?"delay":""}>{Math.round(t.delay)}m</td>
  </tr>})}</tbody></table></div>
 </div>
}