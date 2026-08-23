const typeClass=t=>t==="emergency"?"emergency":t==="freight"?"freight":"passenger";
const headTone=t=>t==="emergency"?"purple":t==="freight"?"amber":"blue";
function pos(t, by){
  const a=by[t.route[t.route_idx]],b=by[t.route[t.route_idx+1]];
  if(!a)return{x:0,y:0};
  if(!b||["arrived","available"].includes(t.status))return{x:a.x,y:a.y};
  const p=Math.max(0,Math.min(1,t.progress));
  return{x:a.x+(b.x-a.x)*p,y:a.y+(b.y-a.y)*p};
}
function pair(a,b){return `${a}-${b}`;}
function legMatches(a,b,e){return (e.from_id===a&&e.to_id===b)||(e.from_id===b&&e.to_id===a);}

function buildTrackPopup(edge,trains,by){
  const occupied=new Set(edge.occupied_by||[]);
  const onTrack=[],waiting=[],scheduled=[];
  trains.forEach(t=>{
    if(!t.started||t.status==="available")return;
    if(occupied.has(t.id)){onTrack.push(t);return;}
    if(legMatches(t.route[t.route_idx],t.route[t.route_idx+1],edge)){waiting.push(t);return;}
    for(let i=t.route_idx+1;i<t.route.length-1;i++){
      if(legMatches(t.route[i],t.route[i+1],edge)){scheduled.push({t,hops:i-t.route_idx});break;}
    }
  });
  scheduled.sort((x,y)=>x.hops-y.hops);
  return {onTrack,waiting,scheduled};
}

<<<<<<< HEAD
export default function NetworkView({stations=[],edges=[],trains=[],platformOccupancy={},junctionSignal={},disaster={},selectedTrainId,onSelectTrain,selectedEdgeId,onSelectEdge,serverCode="",serverName=""}){
=======
export default function NetworkView({stations=[],edges=[],trains=[],platformOccupancy={},junctionSignal={},disaster={},selectedTrainId,onSelectTrain,selectedEdgeId,onSelectEdge}){
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
 const by=Object.fromEntries(stations.map(s=>[s.id,s]));
 const active=trains.filter(t=>t.started && t.status!=="available");
 const manualPairs=new Set();
 trains.filter(t=>t.manual_route).forEach(t=>t.route.slice(t.route_idx).forEach((n,i,arr)=>{
   if(arr[i+1]){manualPairs.add(pair(n,arr[i+1]));manualPairs.add(pair(arr[i+1],n));}
 }));
 const selectedTrain=trains.find(t=>t.id===selectedTrainId);
 const blockedTrainIds=new Set(trains.filter(t=>{
   const e=edges.find(x=>x.id && x.from_id===t.route[t.route_idx] && x.to_id===t.route[t.route_idx+1] || x.id && x.to_id===t.route[t.route_idx] && x.from_id===t.route[t.route_idx+1]);
   return e?.blocked && t.progress>0.001;
 }).map(t=>t.id));
 const selectedPairs=new Set();
 selectedTrain?.route.slice(selectedTrain.route_idx).forEach((n,i,arr)=>{if(arr[i+1]){selectedPairs.add(pair(n,arr[i+1]));selectedPairs.add(pair(arr[i+1],n));}});

 const popupEdge=edges.find(e=>e.id===selectedEdgeId);
 let popup=null;
 if(popupEdge && by[popupEdge.from_id] && by[popupEdge.to_id]){
   const a=by[popupEdge.from_id],b=by[popupEdge.to_id];
   const hPct=(a.x+b.x)/2/760*100, vPct=(a.y+b.y)/2/440*100;
   const {onTrack,waiting,scheduled}=buildTrackPopup(popupEdge,trains,by);
   const alignX=hPct<18?"start":hPct>82?"end":"center";
   const translateX=alignX==="start"?"0%":alignX==="end"?"-100%":"-50%";
   const flipV=vPct<22;
   popup={edge:popupEdge,a,b,onTrack,waiting,scheduled,
     style:{left:`${hPct}%`,top:`${vPct}%`,transform:`translate(${translateX}, ${flipV?"14px":"calc(-100% - 14px)"})`}};
 }

 // Fan out trains that land on (or very near) the same coordinate -- shared
 // stations, turnaround points, and queued-up congestion all put multiple
 // trains at the identical (x,y), which used to render as fully overlapping,
 // unreadable, unclickable badges. Computed once and reused for both the
 // rendered badges and the train detail popup, so the popup anchors to the
 // exact spot the badge is drawn at.
 const placedTrains=(()=>{
   const placed=active.map(t=>({t,p:pos(t,by)}));
   const groups={};
   placed.forEach(item=>{
     const key=`${Math.round(item.p.x/22)}:${Math.round(item.p.y/22)}`;
     (groups[key]=groups[key]||[]).push(item);
   });
   Object.values(groups).forEach(group=>{
     if(group.length<2)return;
     group.forEach((item,i)=>{
       const offset=(i-(group.length-1)/2)*24;
       item.p={x:item.p.x,y:item.p.y+offset};
     });
   });
   return placed;
 })();

 let trainPopup=null;
 if(selectedTrain){
   const placedSel=placedTrains.find(({t})=>t.id===selectedTrain.id);
   const p=placedSel?placedSel.p:pos(selectedTrain,by);
   const hPct=p.x/760*100, vPct=p.y/440*100;
   const alignX=hPct<18?"start":hPct>82?"end":"center";
   const translateX=alignX==="start"?"0%":alignX==="end"?"-100%":"-50%";
   const flipV=vPct<24;
   const fromName=by[selectedTrain.route[selectedTrain.route_idx]]?.name||selectedTrain.route[selectedTrain.route_idx]||"—";
   const toName=by[selectedTrain.route[selectedTrain.route_idx+1]]?.name;
   const held=selectedTrain.status==="held"||selectedTrain.manual_hold;
   const blocked=blockedTrainIds.has(selectedTrain.id);
   trainPopup={t:selectedTrain,fromName,toName,held,blocked,
     style:{left:`${hPct}%`,top:`${vPct}%`,transform:`translate(${translateX}, ${flipV?"26px":"calc(-100% - 26px)"})`}};
 }

 return <div className="card network-card">
  <div className="panel-head network-head">
   <div><div className="section-kicker">SIGNALLING DIAGRAM</div><h3>Network control area</h3></div>
   <div className="legend-inline"><span><i className="lamp green"></i> CLEAR</span><span><i className="lamp red"></i> BLOCKED</span><span><i className="lamp amber"></i> OCCUPIED</span><span><i className="lamp blue"></i> SELECTED / MANUAL</span><span><i className="lamp purple"></i> FREIGHT-ONLY</span></div>
  </div>
  <div className="map-hint">Click a train to inspect/control it · click a track to see its schedule, load & capacity</div>
  <div className="map-stage">
  <svg viewBox="0 0 760 440" className="rail-svg">
   <defs><pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M24 0H0V24" fill="none" stroke="#152331" strokeWidth="1"/></pattern></defs>
   <rect width="760" height="440" fill="url(#grid)" onClick={()=>onSelectEdge?.("")}/>
   {edges.map(e=>{
     const a=by[e.from_id],b=by[e.to_id],occ=(e.occupied_by||[]).length,full=occ>=(e.capacity??1);
     const blocked=e.blocked, manual=manualPairs.has(pair(e.from_id,e.to_id)), selected=selectedPairs.has(pair(e.from_id,e.to_id)), isSelectedEdge=selectedEdgeId===e.id;
     const freightOnly=!!e.freight_only, freightOpen=freightOnly && disaster.active;
     const color=blocked?"#ef6b68":selected?"#55c7e8":manual?"#55c7e8":full?"#e9b85b":freightOnly?"#a58bf0":"#526777";
     const mx=(a.x+b.x)/2,my=(a.y+b.y)/2;
<<<<<<< HEAD
     // Each edge carries its own incident_type so several simultaneous
     // failures (e.g. a flood on one track + a failure on another) each
     // show their correct label instead of one global incident type.
     const incident=(e.incident_type||disaster.incident_type)==="track_failure"?"FAILURE":"FLOOD";
=======
     const incident=disaster.incident_type==="track_failure"?"FAILURE":"FLOOD";
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
     return <g key={e.id} className="track-hit" onClick={(ev)=>{ev.stopPropagation();onSelectEdge?.(selectedEdgeId===e.id?"":e.id)}}>
       <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="transparent" strokeWidth="16"/>
       {isSelectedEdge&&<line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="#dfe9ef" strokeWidth="8" opacity=".18"/>}
       <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="#0b151f" strokeWidth="9"/>
       <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={color} strokeWidth={blocked?5:(selected?4:(e.capacity>1?4:2.5))} strokeDasharray={blocked?"10 6":selected?"7 4":freightOnly?"3 3":"0"}/>
       <rect x={mx-20} y={my-18} width="40" height="16" rx="3" fill="#0b1721" opacity=".94"/>
       <text x={mx} y={my-7} textAnchor="middle" className="track-label">{e.id}</text>
       {freightOnly&&!blocked&&<><rect x={mx-30} y={my+3} width="60" height="15" rx="3" className="freight-tag"/><text x={mx} y={my+14} textAnchor="middle" className="freight-tag-text">{freightOpen?"⚑ EMERGENCY USE":"⚑ FREIGHT ONLY"}</text></>}
       {blocked&&<><rect x={mx-32} y={my+3} width="64" height="17" rx="3" className="incident-tag"/><text x={mx} y={my+15} textAnchor="middle" className="incident-tag-text">▲ {incident}</text></>}
     </g>;
   })}
   {stations.map(s=>{
     const occ=(platformOccupancy[s.id]||[]).length,full=occ>=s.platforms,locked=!!junctionSignal[s.id];
     return <g key={s.id}>
       <circle cx={s.x} cy={s.y} r={s.kind==="hub"?18:14} fill="#0c1822" stroke={locked?"#e9b85b":full?"#ef6b68":"#526777"} strokeWidth="2"/>
       <circle cx={s.x} cy={s.y} r="5" fill={locked?"#e9b85b":full?"#ef6b68":"#57c98b"}/>
       <text x={s.x} y={s.y-27} textAnchor="middle" className="station-name">{s.name}</text>
       <text x={s.x} y={s.y+32} textAnchor="middle" className="platform-label">{occ}/{s.platforms} PLAT</text>
       {locked&&<text x={s.x} y={s.y+45} textAnchor="middle" className="junction-lock">INTERLOCK</text>}
     </g>;
   })}
   {placedTrains.map(({t,p})=>{ const selected=t.id===selectedTrainId; return <g key={t.id} transform={`translate(${p.x},${p.y})`} className="train-hit" onClick={(ev)=>{ev.stopPropagation();onSelectTrain?.(selectedTrainId===t.id?"":t.id)}}>
      {selected&&<circle r="18" className="train-selection"/>}
      <rect x="-38" y="-10" width="76" height="20" rx="2" className={`train-box ${typeClass(t.type)} ${t.status==="held"?"held":""} ${blockedTrainIds.has(t.id)?"blocked-train":""} ${t.manual_route?"manual-route":""}`}/>
      <text textAnchor="middle" y="4" className="train-code">{blockedTrainIds.has(t.id) ? "HALT · " : ""}{t.service_id || t.id}</text>
      {(t.status==="held" || blockedTrainIds.has(t.id))&&<circle cx="34" cy="-10" r="4" fill="#ff3b30"/>}
   </g>})}
  </svg>
  {trainPopup&&<div className="track-popup train-popup" style={trainPopup.style} onClick={ev=>ev.stopPropagation()}>
    <div className="track-popup-head">
      <div><strong>{trainPopup.t.service_id||trainPopup.t.id}</strong><span>{trainPopup.t.type.toUpperCase()} · UNIT {trainPopup.t.unit_id||trainPopup.t.id}</span></div>
      <button onClick={()=>onSelectTrain?.("")} aria-label="Close">×</button>
    </div>
    <div className="track-popup-stats">
      <div><span>STATUS</span><b className={trainPopup.blocked?"red-text":trainPopup.held?"amber-text":"green-text"}>{trainPopup.blocked?"HALTED":trainPopup.held?"HELD":trainPopup.t.status.toUpperCase()}</b></div>
      <div><span>PROGRESS</span><b>{Math.round((trainPopup.t.progress||0)*100)}%</b></div>
      <div className="span-2"><span>CURRENT LEG</span><b>{trainPopup.fromName}{trainPopup.toName?` → ${trainPopup.toName}`:""}</b></div>
      <div><span>COMPLETED WORKINGS</span><b>{trainPopup.t.completed_services||0}</b></div>
      <div><span>ROUTING</span><b>{trainPopup.t.manual_route?"MANUAL":"AUTO"}</b></div>
    </div>
    <div className="track-popup-section">
      <div className="track-popup-label">FULL ROUTE</div>
      <div className="train-popup-route">{trainPopup.t.route.map((n,i)=><span key={i} className={i===trainPopup.t.route_idx?"route-here":i<trainPopup.t.route_idx?"route-done":""}>{by[n]?.name||n}{i<trainPopup.t.route.length-1?" → ":""}</span>)}</div>
    </div>
  </div>}
  {popup&&<div className="track-popup" style={popup.style} onClick={ev=>ev.stopPropagation()}>
    <div className="track-popup-head">
      <div><strong>{popup.edge.id}</strong><span>{popup.a.name} ↔ {popup.b.name}</span></div>
      <button onClick={()=>onSelectEdge?.("")} aria-label="Close">×</button>
    </div>
    <div className="track-popup-stats">
      <div><span>STATUS</span><b className={popup.edge.blocked?"red-text":"green-text"}>{popup.edge.blocked?"BLOCKED":"CLEAR"}</b></div>
      <div><span>OCCUPANCY</span><b>{(popup.edge.occupied_by||[]).length}/{popup.edge.capacity}</b></div>
      <div><span>LENGTH</span><b>{popup.edge.length}km</b></div>
      <div><span>TYPE</span><b>{popup.edge.freight_only?"FREIGHT-ONLY":"MIXED TRAFFIC"}</b></div>
      {popup.edge.max_load>0&&<div className="span-2"><span>LOAD CAPACITY</span><b>{popup.edge.freight_load??0}/{popup.edge.max_load}t{(popup.edge.freight_load??0)>=popup.edge.max_load?" · FULL":""}</b></div>}
    </div>
    <div className="track-popup-section">
      <div className="track-popup-label">ON THIS TRACK · {popup.onTrack.length+popup.waiting.length}</div>
      {popup.onTrack.length===0&&popup.waiting.length===0&&<div className="track-popup-empty">No trains on this section right now</div>}
      {popup.onTrack.map(t=><div key={t.id} className="track-popup-row"><span className={`headcode ${headTone(t.type)}`}>{t.service_id||t.id}</span><span className="track-popup-meta">{Math.round((t.progress||0)*100)}% · {by[t.route[t.route_idx]]?.name}→{by[t.route[t.route_idx+1]]?.name}</span></div>)}
      {popup.waiting.map(t=><div key={t.id} className="track-popup-row"><span className={`headcode ${headTone(t.type)}`}>{t.service_id||t.id}</span><span className="track-popup-meta amber-text">AWAITING DEPARTURE</span></div>)}
    </div>
    <div className="track-popup-section">
      <div className="track-popup-label">COMING UP LATER · {popup.scheduled.length}</div>
      {popup.scheduled.length===0&&<div className="track-popup-empty">No other services routed through this section</div>}
      {popup.scheduled.slice(0,6).map(({t,hops})=><div key={t.id} className="track-popup-row"><span className={`headcode ${headTone(t.type)}`}>{t.service_id||t.id}</span><span className="track-popup-meta">{hops===1?"NEXT LEG":`${hops} LEGS AWAY`}</span></div>)}
      {popup.scheduled.length>6&&<div className="track-popup-empty">+{popup.scheduled.length-6} more</div>}
    </div>
  </div>}
  </div>
  <div className="network-footer"><span>TRACK OCCUPANCY: LIVE</span><span>BLOCK DETECTION: ENABLED</span><span>RED = ROUTING PROHIBITED</span><span>CLICK TRACK / TRAIN FOR CONTROL</span></div>
 </div>
}
