import {useEffect,useRef} from "react";
function time(m){const n=Math.floor(m),h=Math.floor(n/60)%24;return `${String(h).padStart(2,"0")}:${String(n%60).padStart(2,"0")}`}
const tone=l=>({critical:"red",emergency:"purple",reroute:"blue",arrive:"green",freight:"amber",platform:"red",track:"amber"}[l]||"muted");
export default function EventLog({events=[]}){const ref=useRef();useEffect(()=>{if(ref.current)ref.current.scrollTop=ref.current.scrollHeight},[events]);return <div className="card event-card">
 <div className="panel-head"><div><div className="section-kicker">TELEPRINTER</div><h3>Operational log</h3></div><span className="live-dot">● LIVE</span></div>
 <div ref={ref} className="event-stream">{events.map((e,i)=><div className="event-line" key={i}><span className="event-time">{time(e.t)}</span><span className={`event-marker ${tone(e.level)}`}>■</span><span>{e.text}</span></div>)}<div className="cursor">_</div></div>
 </div>}
