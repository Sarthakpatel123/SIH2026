import { useState, useEffect, useMemo, useRef } from "react";
import { MapContainer, useMap, useMapEvents } from "./MapLibreCompat";
import { latLngPointsToBounds } from "../maplibre";

const typeClass=t=>t==="emergency"?"emergency":t==="freight"?"freight":"passenger";
const headTone=t=>t==="emergency"?"purple":t==="freight"?"amber":"blue";

// ---------------------------------------------------------------------------
// Shared geometry/business helpers -- coordinate-system agnostic (operate on
// plain {x,y} pixel objects), reused unchanged by both the fictional-sector
// SVG canvas AND the real-geometry MapLibre map below.
// ---------------------------------------------------------------------------
function segLen(p,q){return Math.hypot(q.x-p.x,q.y-p.y);}
function pathLength(points){let t=0;for(let i=1;i<points.length;i++)t+=segLen(points[i-1],points[i]);return t;}
function pointAtProgress(points,progress){
  if(!points.length)return{x:0,y:0};
  if(points.length===1)return points[0];
  const total=pathLength(points);
  if(total<=0)return points[0];
  const target=Math.max(0,Math.min(1,progress))*total;
  let acc=0;
  for(let i=1;i<points.length;i++){
    const l=segLen(points[i-1],points[i]);
    if(acc+l>=target||i===points.length-1){
      const sp=l>0?(target-acc)/l:0;
      return{x:points[i-1].x+(points[i].x-points[i-1].x)*sp, y:points[i-1].y+(points[i].y-points[i-1].y)*sp};
    }
    acc+=l;
  }
  return points[points.length-1];
}
function pointsToStr(points){return points.map(p=>`${p.x},${p.y}`).join(" ");}
function pos(t, by, geomByLeg){
  const frm=t.route[t.route_idx], to=t.route[t.route_idx+1];
  const a=by[frm];
  if(!a)return{x:0,y:0};
  if(!to||["arrived","available"].includes(t.status))return{x:a.x,y:a.y};
  const p=Math.max(0,Math.min(1,t.progress));
  const points=geomByLeg?.[`${frm}|${to}`];
  if(points&&points.length>1)return pointAtProgress(points,p);
  const b=by[to];
  if(!b)return{x:a.x,y:a.y};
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
function blockedTrainIdsOf(trains, edges){
  return new Set(trains.filter(t=>{
    const e=edges.find(x=>x.id && x.from_id===t.route[t.route_idx] && x.to_id===t.route[t.route_idx+1] || x.id && x.to_id===t.route[t.route_idx] && x.from_id===t.route[t.route_idx+1]);
    return e?.blocked && t.progress>0.001;
  }).map(t=>t.id));
}
function manualPairsOf(trains){
  const s=new Set();
  trains.filter(t=>t.manual_route).forEach(t=>t.route.slice(t.route_idx).forEach((n,i,arr)=>{
    if(arr[i+1]){s.add(pair(n,arr[i+1]));s.add(pair(arr[i+1],n));}
  }));
  return s;
}
function selectedPairsOf(selectedTrain){
  const s=new Set();
  selectedTrain?.route.slice(selectedTrain.route_idx).forEach((n,i,arr)=>{if(arr[i+1]){s.add(pair(n,arr[i+1]));s.add(pair(arr[i+1],n));}});
  return s;
}
function fanOutTrains(active, by, geomByLeg, zoom=13){
  // Never move a train away from its true projected rail position. Earlier
  // versions used screen-space fan-out, which becomes geographically huge
  // when zoomed out. Overlap is handled by selection/popup, not displacement.
  return active.map(t=>({t,p:pos(t,by,geomByLeg)}));
  /*
  const placed=active.map(t=>({t,p:pos(t,by,geomByLeg)}));
  const groups={};
  placed.forEach(item=>{
    const key=`${Math.round(item.p.x/22)}:${Math.round(item.p.y/22)}`;
    (groups[key]=groups[key]||[]).push(item);
  });
  Object.values(groups).forEach(group=>{
    if(group.length<2)return;
    group.forEach((item,i)=>{
      // Keep trains anchored to the real projected rail position. Large fixed
      // pixel offsets become huge geographic displacements when zoomed out.
      const spread = zoom >= 13 ? 8 : zoom >= 11 ? 5 : 0;
      const offset=(i-(group.length-1)/2)*spread;
      item.p={x:item.p.x,y:item.p.y+offset};
    });
  });
  return placed;
  */
}

// ---------------------------------------------------------------------------
// Shared card chrome (header/legend/footer) so both render paths stay
// visually identical -- only the map surface in between differs.
// ---------------------------------------------------------------------------
function NetworkCardShell({mapHint, children}){
  return <div className="card network-card">
    <div className="panel-head network-head">
      <div><div className="section-kicker">SIGNALLING DIAGRAM</div><h3>Network control area</h3></div>
      <div className="legend-inline"><span><i className="lamp green"></i> CLEAR</span><span><i className="lamp red"></i> BLOCKED</span><span><i className="lamp amber"></i> OCCUPIED</span><span><i className="lamp blue"></i> SELECTED / MANUAL</span><span><i className="lamp purple"></i> FREIGHT-ONLY</span></div>
    </div>
    <div className="map-hint">{mapHint}</div>
    {children}
    <div className="network-footer"><span>TRACK OCCUPANCY: LIVE</span><span>BLOCK DETECTION: ENABLED</span><span>RED = ROUTING PROHIBITED</span><span>CLICK TRACK / TRAIN FOR CONTROL</span><span title="Station positions and track geometry are derived from OpenStreetMap community data, not official Indian Railways topology.">TRACK GEOMETRY: OSM-DERIVED, NOT OFFICIAL</span></div>
  </div>;
}

function TrackPopupCard({popup, onSelectEdge}){
  if(!popup)return null;
  return <div className="track-popup" style={{position:"absolute",zIndex:600,...popup.style}} onClick={ev=>ev.stopPropagation()}>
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
      {popup.onTrack.map(t=><div key={t.id} className="track-popup-row"><span className={`headcode ${headTone(t.type)}`}>{t.service_id||t.id}</span><span className="track-popup-meta">{Math.round((t.progress||0)*100)}% · {popup.a.id===t.route[t.route_idx]?popup.a.name:popup.b.name}→{popup.a.id===t.route[t.route_idx]?popup.b.name:popup.a.name}</span></div>)}
      {popup.waiting.map(t=><div key={t.id} className="track-popup-row"><span className={`headcode ${headTone(t.type)}`}>{t.service_id||t.id}</span><span className="track-popup-meta amber-text">AWAITING DEPARTURE</span></div>)}
    </div>
    <div className="track-popup-section">
      <div className="track-popup-label">COMING UP LATER · {popup.scheduled.length}</div>
      {popup.scheduled.length===0&&<div className="track-popup-empty">No other services routed through this section</div>}
      {popup.scheduled.slice(0,6).map(({t,hops})=><div key={t.id} className="track-popup-row"><span className={`headcode ${headTone(t.type)}`}>{t.service_id||t.id}</span><span className="track-popup-meta">{hops===1?"NEXT LEG":`${hops} LEGS AWAY`}</span></div>)}
      {popup.scheduled.length>6&&<div className="track-popup-empty">+{popup.scheduled.length-6} more</div>}
    </div>
  </div>;
}

function TrainPopupCard({trainPopup, by, onSelectTrain}){
  if(!trainPopup)return null;
  return <div className="track-popup train-popup" style={{position:"absolute",zIndex:600,...trainPopup.style}} onClick={ev=>ev.stopPropagation()}>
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
  </div>;
}

// =============================================================================
// SYNTHETIC PATH -- fictional sectors (12-station hand-placed x/y grid).
// Unchanged from the original implementation.
// =============================================================================
function SyntheticNetworkView({stations,edges,trains,platformOccupancy,junctionSignal,disaster,selectedTrainId,onSelectTrain,selectedEdgeId,onSelectEdge}){
  const canvasW=760, canvasH=440;
  const by=Object.fromEntries(stations.map(s=>[s.id,{...s,x:s.x,y:s.y}]));
  const degreeById = {};
  edges.forEach(e=>{
    degreeById[e.from_id] = (degreeById[e.from_id] || 0) + 1;
    degreeById[e.to_id] = (degreeById[e.to_id] || 0) + 1;
  });
  const edgeGeom={}, geomByLeg={};
  visibleEdges.forEach(e=>{
    const a=by[e.from_id], b=by[e.to_id];
    if(!a||!b)return;
    const points=[{x:a.x,y:a.y},{x:b.x,y:b.y}];
    edgeGeom[e.id]=points;
    geomByLeg[`${e.from_id}|${e.to_id}`]=points;
    geomByLeg[`${e.to_id}|${e.from_id}`]=[...points].reverse();
  });
  // Only render trains whose current leg touches the visible geographic
  // window. The national fleet remains fully available in state for the
  // dispatcher; off-screen trains simply do not create SVG nodes.
  const active=trains.filter(t=>{
    if(!t.started || t.status==="available") return false;
    const from=t.route?.[t.route_idx], to=t.route?.[t.route_idx+1];
    return visibleIds.has(from) || visibleIds.has(to) || t.id===selectedTrainId;
  });
  const manualPairs=manualPairsOf(trains);
  const selectedTrain=trains.find(t=>t.id===selectedTrainId);
  const blockedTrainIds=blockedTrainIdsOf(trains, edges);
  const selectedPairs=selectedPairsOf(selectedTrain);

  const popupEdge=edges.find(e=>e.id===selectedEdgeId);
  if (popupEdge && !visibleEdges.some(e=>e.id===popupEdge.id)) {
    const a=stations.find(s=>s.id===popupEdge.from_id), b=stations.find(s=>s.id===popupEdge.to_id);
    if (a && b) {
      visibleStations.push(a,b);
      visibleIds.add(a.id); visibleIds.add(b.id);
      by[a.id]={...a, ...project(a.lat,a.lng)};
      by[b.id]={...b, ...project(b.lat,b.lng)};
      visibleEdges.push(popupEdge);
      const points=popupEdge.geometry?.length>1
        ? popupEdge.geometry.map(([lng,lat])=>project(lat,lng))
        : [by[a.id],by[b.id]];
      edgeGeom[popupEdge.id]=points;
      geomByLeg[`${a.id}|${b.id}`]=points;
      geomByLeg[`${b.id}|${a.id}`]=[...points].reverse();
    }
  }
  let popup=null;
  if(popupEdge && by[popupEdge.from_id] && by[popupEdge.to_id]){
    const a=by[popupEdge.from_id],b=by[popupEdge.to_id];
    const mid=pointAtProgress(edgeGeom[popupEdge.id]||[a,b],0.5);
    const fracX=mid.x/canvasW, fracY=mid.y/canvasH;
    const {onTrack,waiting,scheduled}=buildTrackPopup(popupEdge,trains,by);
    const alignX=fracX<0.18?"start":fracX>0.82?"end":"center";
    const translateX=alignX==="start"?"0%":alignX==="end"?"-100%":"-50%";
    const flipV=fracY<0.22;
    popup={edge:popupEdge,a,b,onTrack,waiting,scheduled,
      style:{left:`${fracX*100}%`,top:`${fracY*100}%`,transform:`translate(${translateX}, ${flipV?"14px":"calc(-100% - 14px)"})`}};
  }
  const placedTrains=fanOutTrains(active, by, geomByLeg, map.getZoom());
  let trainPopup=null;
  if(selectedTrain){
    const placedSel=placedTrains.find(({t})=>t.id===selectedTrain.id);
    const p=placedSel?placedSel.p:pos(selectedTrain,by,geomByLeg);
    const fracX=p.x/canvasW, fracY=p.y/canvasH;
    const alignX=fracX<0.18?"start":fracX>0.82?"end":"center";
    const translateX=alignX==="start"?"0%":alignX==="end"?"-100%":"-50%";
    const flipV=fracY<0.24;
    const fromName=by[selectedTrain.route[selectedTrain.route_idx]]?.name||selectedTrain.route[selectedTrain.route_idx]||"—";
    const toName=by[selectedTrain.route[selectedTrain.route_idx+1]]?.name;
    const held=selectedTrain.status==="held"||selectedTrain.manual_hold;
    const blocked=blockedTrainIds.has(selectedTrain.id);
    trainPopup={t:selectedTrain,fromName,toName,held,blocked,
      style:{left:`${fracX*100}%`,top:`${fracY*100}%`,transform:`translate(${translateX}, ${flipV?"26px":"calc(-100% - 26px)"})`}};
  }

  return <NetworkCardShell mapHint="Click a train to inspect/control it · click a track to see its schedule, load & capacity">
    <div className="map-stage">
      <svg viewBox={`0 0 ${canvasW} ${canvasH}`} className="rail-svg">
        <defs><pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M24 0H0V24" fill="none" stroke="#152331" strokeWidth="1"/></pattern></defs>
        <rect width={canvasW} height={canvasH} fill="url(#grid)" onClick={()=>onSelectEdge?.("")}/>
        {edges.map(e=>{
          const points=edgeGeom[e.id];
          if(!points)return null;
          const ptStr=pointsToStr(points);
          const occ=(e.occupied_by||[]).length,full=occ>=(e.capacity??1);
          const blocked=e.blocked, manual=manualPairs.has(pair(e.from_id,e.to_id)), selected=selectedPairs.has(pair(e.from_id,e.to_id)), isSelectedEdge=selectedEdgeId===e.id;
          const freightOnly=!!e.freight_only, freightOpen=freightOnly && disaster.active;
          const color=blocked?"#ef6b68":selected?"#55c7e8":manual?"#55c7e8":full?"#e9b85b":freightOnly?"#a58bf0":"#526777";
          const {x:mx,y:my}=pointAtProgress(points,0.5);
          const incident=(e.incident_type||disaster.incident_type)==="track_failure"?"FAILURE":"FLOOD";
          return <g key={e.id} className="track-hit" onClick={(ev)=>{ev.stopPropagation();onSelectEdge?.(selectedEdgeId===e.id?"":e.id)}}>
            <polyline points={ptStr} fill="none" stroke="transparent" strokeWidth="16"/>
            {isSelectedEdge&&<polyline points={ptStr} fill="none" stroke="#dfe9ef" strokeWidth="8" opacity=".18"/>}
            <polyline points={ptStr} fill="none" stroke="#0b151f" strokeWidth="9"/>
            <polyline points={ptStr} fill="none" stroke={color} strokeWidth={blocked?5:(selected?4:(e.capacity>1?4:2.5))} strokeDasharray={blocked?"10 6":selected?"7 4":freightOnly?"3 3":"0"}/>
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
      <TrainPopupCard trainPopup={trainPopup} by={by} onSelectTrain={onSelectTrain}/>
      <TrackPopupCard popup={popup} onSelectEdge={onSelectEdge}/>
    </div>
  </NetworkCardShell>;
}

// =============================================================================
// GEO PATH -- real-data servers (Mumbai/Chennai/Delhi). Real Leaflet basemap
// (vector dark basemap) with an SVG overlay fed by LIVE projected pixel
// coordinates from MapLibre itself, so every helper above (pos, buildTrackPopup,
// the train fan-out) works completely unchanged -- only the coordinate SOURCE
// differs from the fictional path (MapLibre's real projection vs. hand-placed
// x/y). MapLibre owns zoom/pan natively; nothing here manages its own zoom state.
// =============================================================================
function useLiveProjector(){
  const map=useMap();
  const [,bump]=useState(0);
  useMapEvents({move(){bump(x=>x+1)}, zoom(){bump(x=>x+1)}, resize(){bump(x=>x+1)}});
  return (lat,lng)=>{ const p=map.latLngToContainerPoint([lat,lng]); return {x:p.x,y:p.y}; };
}

// Greedy label placement: at ANY zoom level (including the very first
// fit-to-bounds view, before the person has zoomed at all) show as many
// station-name labels as will fit without overlapping, instead of hiding
// every label below a fixed zoom threshold. Hubs are placed first since
// they're the more important stations to always name; every other station
// gets a label too as soon as there's room, and more labels appear
// automatically as the person zooms in and stations spread apart on
// screen -- no manual zoom is required to see the network by name.
function declutterLabels(stationList){
  const placed=[];
  const visible=new Set();
  const ordered=[...stationList].sort((a,b)=>(a.kind==="hub"?0:1)-(b.kind==="hub"?0:1));
  for(const s of ordered){
    const w=Math.max(26, s.name.length*5.3), h=13;
    const box={x0:s.x-w/2, x1:s.x+w/2, y0:s.y-22-h, y1:s.y-22};
    const overlaps=placed.some(b=>!(box.x1<b.x0||box.x0>b.x1||box.y1<b.y0||box.y0>b.y1));
    if(!overlaps){ placed.push(box); visible.add(s.id); }
  }
  return visible;
}

function FitToStations({stations, serverId, mapFocus}){
  const map=useMap();
  const fittedKey=useRef("");
  useEffect(()=>{
    const focusKey = mapFocus && Number.isFinite(mapFocus.lat) && Number.isFinite(mapFocus.lng) ? `:${mapFocus.lat}:${mapFocus.lng}` : "";
    const key = `${serverId || ""}:${stations.length}:${stations[0]?.id || ""}:${stations[stations.length-1]?.id || ""}${focusKey}`;
    if (!stations.length || fittedKey.current === key) return;

    // Jumping straight to a search result (duration: 0, i.e. an instant
    // jumpTo) right as this brand-new map finishes loading a 9k+ station
    // style can land while MapLibre's own sprite/collision-index bookkeeping
    // for the just-loaded style is still settling. Hitting that internally
    // throws deep in the vendor bundle ("Cannot read properties of
    // undefined (reading 'find')") -- outside our code, but it still
    // unmounts our whole map subtree if uncaught. A short animated flyTo
    // instead of an instant jump avoids forcing that state transition in a
    // single tick, and the try/catch + one-frame retry below is a backstop
    // in case it still happens on a slower device.
    const goToFocus = () => map.flyTo({ center: [mapFocus.lng, mapFocus.lat], zoom: 11, duration: 300 });
    const goToBounds = () => {
      const pts=stations.filter(s=>Number.isFinite(Number(s.lat)) && Number.isFinite(Number(s.lng))).map(s=>[Number(s.lat),Number(s.lng)]);
      if(!pts.length) return;
      const bounds = latLngPointsToBounds(pts);
      if (bounds) map.fitBounds(bounds,{padding:[36,36]});
    };
    const hasFocus = mapFocus && Number.isFinite(mapFocus.lat) && Number.isFinite(mapFocus.lng);
    const run = hasFocus ? goToFocus : goToBounds;
    try {
      run();
      fittedKey.current = key;
    } catch (err) {
      console.error("Map fit/flyTo failed, retrying next frame:", err);
      requestAnimationFrame(() => {
        try { run(); fittedKey.current = key; } catch (err2) { console.error("Retry also failed:", err2); }
      });
    }
  },[stations,serverId,map,mapFocus]);
  return null;
}

function GeoZoomControls({stations}){
  const map=useMap();
  const [,bump]=useState(0);
  useMapEvents({zoomend(){bump(x=>x+1)}});
  return <div className="map-zoom-controls geo-zoom-controls">
    <button onClick={()=>map.zoomIn()} aria-label="Zoom in">+</button>
    <span className="map-zoom-level">Z{map.getZoom()}</span>
    <button onClick={()=>map.zoomOut()} aria-label="Zoom out">−</button>
    <button onClick={()=>{
      const pts=stations.filter(s=>s.lat||s.lng).map(s=>[s.lat,s.lng]);
      if(pts.length){ const bounds = latLngPointsToBounds(pts); if (bounds) map.fitBounds(bounds,{padding:[36,36]}); }
    }} className="map-zoom-fit">Fit</button>
  </div>;
}

function GeoOverlay({stations,edges,trains,platformOccupancy,junctionSignal,disaster,selectedTrainId,onSelectTrain,selectedEdgeId,onSelectEdge,tilesVisible}){
  const project=useLiveProjector();
  const map=useMap();
  const box=map.getSize();
  const zoom=map.getZoom();

  // The India network can contain 10k+ stations and many thousands of track
  // segments. Do not project or create SVG nodes for the entire country on
  // every map movement / simulation tick. Keep a generous geographic margin
  // so nearby track segments remain visible while sharply reducing the DOM
  // and projection workload at a Lucknow/Mumbai/Delhi-level zoom.
  const bounds=map.getBounds();
  const margin=zoom >= 12 ? 0.18 : zoom >= 10 ? 0.35 : zoom >= 8 ? 0.65 : 1.25;
  const south=bounds.getSouth()-margin, north=bounds.getNorth()+margin;
  const west=bounds.getWest()-margin, east=bounds.getEast()+margin;
  const inView=(s)=>{
    const lat=Number(s.lat), lng=Number(s.lng);
    return Number.isFinite(lat)&&Number.isFinite(lng)&&lat>=south&&lat<=north&&lng>=west&&lng<=east;
  };

  const visibleStations=stations.filter(inView);
  const visibleIds=new Set(visibleStations.map(s=>s.id));
  const visibleEdges=edges.filter(e=>visibleIds.has(e.from_id)||visibleIds.has(e.to_id));

  // Include the far endpoint of each visible segment for projection, without
  // turning that endpoint into an independently rendered station node. This
  // keeps track lines continuous at the viewport boundary.
  const renderStationIds=new Set(visibleIds);
  visibleEdges.forEach(e=>{ renderStationIds.add(e.from_id); renderStationIds.add(e.to_id); });
  const renderStations=stations.filter(s=>renderStationIds.has(s.id));

  const by={};
  renderStations.forEach(s=>{ by[s.id]={...s, ...project(s.lat,s.lng)}; });
  // Used below to decide which stations are "important" enough to always
  // show at overview zoom (see the sector-overview decluttering comment
  // further down). Computed here, from edges, the same way
  // SyntheticNetworkView does it -- this was previously only defined in
  // SyntheticNetworkView and referenced here without being computed,
  // which threw "degreeById is not defined" and crashed the whole overlay
  // any time this component rendered (i.e. every real geo/national map).
  const degreeById = {};
  visibleEdges.forEach(e=>{
    degreeById[e.from_id] = (degreeById[e.from_id] || 0) + 1;
    degreeById[e.to_id] = (degreeById[e.to_id] || 0) + 1;
  });
  // National/sector maps become unreadable when every station and train is
  // labelled at overview zoom. Keep the topology visible, but progressively
  // reveal operational detail as the operator zooms in.
  const allProjected = Object.values(by);
  const labelVisible = useMemo(() => {
    if (zoom <= 7) {
      // BUG (found via a real national-scale render): this tier returned
      // every kind==="hub" station's id directly, with no overlap check at
      // all -- the other two tiers below both run their candidates through
      // declutterLabels, this one never did. That was invisible as long as
      // "hub" stayed a small, curated-feeling set (true at Maharashtra
      // scale), but kind_for() classifying every "Junction"-named station
      // as hub meant this tier could receive 1000+ candidates nationally,
      // all rendered unconditionally -- hence stacked, overlapping text.
      // Now always decluttered, same as the other tiers, plus a hard cap
      // as a second line of defense so a future classification surprise
      // can't reproduce this: at whole-country zoom, more than ~60 labels
      // is unreadable regardless of how "hub" ends up being defined.
      const hubs = allProjected.filter(s => s.kind === "hub");
      const ranked = [...hubs].sort((a, b) => (b.platforms || 0) - (a.platforms || 0)).slice(0, 60);
      return declutterLabels(ranked);
    }
    if (zoom <= 9) {
      const important = allProjected.filter(s => s.kind === "hub" || s.platforms >= 4 || junctionSignal[s.id]);
      return declutterLabels(important);
    }
    return declutterLabels(allProjected);
  }, [zoom, stations, junctionSignal]);

  const edgeGeom={}, geomByLeg={};
  visibleEdges.forEach(e=>{
    const a=by[e.from_id], b=by[e.to_id];
    if(!a||!b)return;
    let points;
    if(e.geometry && e.geometry.length>1){
      points=e.geometry.map(([lng,lat])=>project(lat,lng));
    }else{
      points=[{x:a.x,y:a.y},{x:b.x,y:b.y}];
    }
    edgeGeom[e.id]=points;
    geomByLeg[`${e.from_id}|${e.to_id}`]=points;
    geomByLeg[`${e.to_id}|${e.from_id}`]=[...points].reverse();
  });

  // Only render trains whose current leg touches the visible geographic
  // window. The national fleet remains fully available in state for the
  // dispatcher; off-screen trains simply do not create SVG nodes.
  const active=trains.filter(t=>{
    if(!t.started || t.status==="available") return false;
    const from=t.route?.[t.route_idx], to=t.route?.[t.route_idx+1];
    return visibleIds.has(from) || visibleIds.has(to) || t.id===selectedTrainId;
  });
  const manualPairs=manualPairsOf(trains);
  const selectedTrain=trains.find(t=>t.id===selectedTrainId);
  const blockedTrainIds=blockedTrainIdsOf(trains, edges);
  const selectedPairs=selectedPairsOf(selectedTrain);

  const popupEdge=edges.find(e=>e.id===selectedEdgeId);
  if (popupEdge && !visibleEdges.some(e=>e.id===popupEdge.id)) {
    const a=stations.find(s=>s.id===popupEdge.from_id), b=stations.find(s=>s.id===popupEdge.to_id);
    if (a && b) {
      visibleStations.push(a,b);
      visibleIds.add(a.id); visibleIds.add(b.id);
      by[a.id]={...a, ...project(a.lat,a.lng)};
      by[b.id]={...b, ...project(b.lat,b.lng)};
      visibleEdges.push(popupEdge);
      const points=popupEdge.geometry?.length>1
        ? popupEdge.geometry.map(([lng,lat])=>project(lat,lng))
        : [by[a.id],by[b.id]];
      edgeGeom[popupEdge.id]=points;
      geomByLeg[`${a.id}|${b.id}`]=points;
      geomByLeg[`${b.id}|${a.id}`]=[...points].reverse();
    }
  }
  let popup=null;
  if(popupEdge && by[popupEdge.from_id] && by[popupEdge.to_id]){
    const a=by[popupEdge.from_id],b=by[popupEdge.to_id];
    const mid=pointAtProgress(edgeGeom[popupEdge.id]||[a,b],0.5);
    const {onTrack,waiting,scheduled}=buildTrackPopup(popupEdge,trains,by);
    const alignX=mid.x<box.x*0.18?"start":mid.x>box.x*0.82?"end":"center";
    const translateX=alignX==="start"?"0%":alignX==="end"?"-100%":"-50%";
    const flipV=mid.y<box.y*0.22;
    popup={edge:popupEdge,a,b,onTrack,waiting,scheduled,
      style:{left:`${mid.x}px`,top:`${mid.y}px`,transform:`translate(${translateX}, ${flipV?"14px":"calc(-100% - 14px)"})`}};
  }
  const placedTrains=fanOutTrains(active, by, geomByLeg, map.getZoom());
  let trainPopup=null;
  if(selectedTrain){
    const placedSel=placedTrains.find(({t})=>t.id===selectedTrain.id);
    const p=placedSel?placedSel.p:pos(selectedTrain,by,geomByLeg);
    const alignX=p.x<box.x*0.18?"start":p.x>box.x*0.82?"end":"center";
    const translateX=alignX==="start"?"0%":alignX==="end"?"-100%":"-50%";
    const flipV=p.y<box.y*0.24;
    const fromName=by[selectedTrain.route[selectedTrain.route_idx]]?.name||selectedTrain.route[selectedTrain.route_idx]||"—";
    const toName=by[selectedTrain.route[selectedTrain.route_idx+1]]?.name;
    const held=selectedTrain.status==="held"||selectedTrain.manual_hold;
    const blocked=blockedTrainIds.has(selectedTrain.id);
    trainPopup={t:selectedTrain,fromName,toName,held,blocked,
      style:{left:`${p.x}px`,top:`${p.y}px`,transform:`translate(${translateX}, ${flipV?"26px":"calc(-100% - 26px)"})`}};
  }

  return <>
    <svg className="geo-overlay-svg" width="100%" height="100%">
      <rect width="100%" height="100%" fill="transparent" style={{pointerEvents:"none"}} />
      {visibleEdges.map(e=>{
        const points=edgeGeom[e.id];
        if(!points)return null;
        const ptStr=pointsToStr(points);
        const occ=(e.occupied_by||[]).length,full=occ>=(e.capacity??1);
        const blocked=e.blocked, manual=manualPairs.has(pair(e.from_id,e.to_id)), selected=selectedPairs.has(pair(e.from_id,e.to_id)), isSelectedEdge=selectedEdgeId===e.id;
        const freightOnly=!!e.freight_only, freightOpen=freightOnly && disaster.active;
        const color=blocked?"#ef6b68":selected?"#55c7e8":manual?"#55c7e8":full?"#e9b85b":freightOnly?"#a58bf0":"#7f95a6";
        const {x:mx,y:my}=pointAtProgress(points,0.5);
        const incident=(e.incident_type||disaster.incident_type)==="track_failure"?"FAILURE":"FLOOD";
        const showLabel=zoom>=12;
        return <g key={e.id} className="track-hit" style={{pointerEvents:"auto"}} onClick={(ev)=>{ev.stopPropagation();onSelectEdge?.(selectedEdgeId===e.id?"":e.id)}}>
          <polyline points={ptStr} fill="none" stroke="transparent" strokeWidth="14"/>
          {isSelectedEdge&&<polyline points={ptStr} fill="none" stroke="#dfe9ef" strokeWidth="7" opacity=".18"/>}
          <polyline points={ptStr} fill="none" stroke="#05090d" strokeWidth="5" opacity=".85"/>
          <polyline points={ptStr} fill="none" stroke={color} strokeWidth={blocked?4:(selected?3.2:(e.capacity>1?3:2))} strokeDasharray={blocked?"9 5":selected?"6 3":freightOnly?"3 3":"0"}/>
          {showLabel && <>
            <rect x={mx-18} y={my-16} width="36" height="14" rx="3" fill="#0b1721" opacity=".9"/>
            <text x={mx} y={my-6} textAnchor="middle" className="track-label geo-track-label">{e.id}</text>
          </>}
          {freightOnly&&!blocked&&showLabel&&<><rect x={mx-28} y={my+2} width="56" height="13" rx="3" className="freight-tag"/><text x={mx} y={my+12} textAnchor="middle" className="freight-tag-text">{freightOpen?"⚑ EMERGENCY":"⚑ FREIGHT"}</text></>}
          {blocked&&<><rect x={mx-30} y={my+2} width="60" height="15" rx="3" className="incident-tag"/><text x={mx} y={my+13} textAnchor="middle" className="incident-tag-text">▲ {incident}</text></>}
        </g>;
      })}
      {visibleStations.map(s=>{
        const p=by[s.id]; if(!p)return null;
        const occ=(platformOccupancy[s.id]||[]).length,full=occ>=s.platforms,locked=!!junctionSignal[s.id];
        const showLabel=labelVisible.has(s.id);
        // At sector overview zoom, render only operationally meaningful nodes.
        // The physical rail remains visible underneath, while hundreds of
        // identical station circles no longer turn the map into a bead string.
        const degree=degreeById[s.id] || 0;
        const important=s.kind==="hub" || degree>=3 || locked || full || occ>0 || s.id===selectedTrain?.route?.[selectedTrain.route_idx];
        const showNode=zoom>=8 || important;
        if(!showNode)return null;
        // The PostGIS/Martin tile layer (PostgisRailLayer, rendered underneath
        // this SVG -- see POSTGIS_TILE_PIPELINE.md) already draws a plain dot
        // for every station's static location. Drawing that same plain dot
        // again here was pure redundant DOM/paint work on the busiest
        // rendering path in the app: thousands of SVG circles for stations
        // with nothing live happening at them. When the tile layer is on,
        // the SVG now only draws a circle when it has actual live state to
        // show -- occupancy, a locked junction signal, or the selected
        // train sitting there -- i.e. exactly the cases where the colour
        // differs from the tile layer's static grey dot. Everything else
        // relies on the tile layer for its dot and keeps only its (possible)
        // label here. If the tile layer is off (no loader run yet, or the
        // operator toggled TILES: OFF), fall back to drawing every plain dot
        // ourselves -- same behaviour as before this change -- since nothing
        // underneath is providing it.
        const hasLiveState = locked || full || occ>0 || s.id===selectedTrain?.route?.[selectedTrain.route_idx];
        const drawPlainDot = !tilesVisible;
        if(!hasLiveState && !drawPlainDot && !showLabel)return null;
        return <g key={s.id}>
          {(hasLiveState || drawPlainDot) && <>
            <circle cx={p.x} cy={p.y} r={s.kind==="hub"?8:(zoom>=9?5:3.5)} fill="#0c1822" stroke={locked?"#e9b85b":full?"#ef6b68":"#7f95a6"} strokeWidth={zoom>=9?2:1.4}/>
            <circle cx={p.x} cy={p.y} r={zoom>=9?3:2} fill={locked?"#e9b85b":full?"#ef6b68":"#57c98b"}/>
          </>}
          {showLabel && <text x={p.x} y={p.y-12} textAnchor="middle" className="station-name geo-station-name">{s.name}</text>}
        </g>;
      })}
      {placedTrains.map(({t,p})=>{
        const selected=t.id===selectedTrainId;
        const z=zoom;
        const overview=z<=7;
        const compact=z>=8 && z<=10;
        const trainScale=overview?0.78:compact?0.88:1;
        return <g key={t.id} transform={`translate(${p.x},${p.y}) scale(${trainScale})`} className={`train-hit geo-train ${overview?"overview":""}`} style={{pointerEvents:"auto"}} onClick={(ev)=>{ev.stopPropagation();onSelectTrain?.(selectedTrainId===t.id?"":t.id)}}>
        {selected&&<circle r="16" className="train-selection"/>}
        {overview ? (
          <circle r="4.5" className={`train-dot ${typeClass(t.type)} ${blockedTrainIds.has(t.id)?"blocked-train":""}`} />
        ) : (
          <>
            <rect x={compact?"-25":"-34"} y={compact?"-7":"-9"} width={compact?"50":"68"} height={compact?"14":"18"} rx="3" className={`train-box ${typeClass(t.type)} ${t.status==="held"?"held":""} ${blockedTrainIds.has(t.id)?"blocked-train":""} ${t.manual_route?"manual-route":""}`}/>
            <text textAnchor="middle" y={compact?"3":"4"} className="train-code geo-train-code">{blockedTrainIds.has(t.id) ? "HALT · " : ""}{t.service_id || t.id}</text>
            {(t.status==="held" || blockedTrainIds.has(t.id))&&<circle cx={compact?"21":"30"} cy={compact?"-7":"-9"} r="3.5" fill="#ff3b30"/>}
          </>
        )}
      </g>})}
    </svg>
    <TrainPopupCard trainPopup={trainPopup} by={by} onSelectTrain={onSelectTrain}/>
    <TrackPopupCard popup={popup} onSelectEdge={onSelectEdge}/>
  </>;
}

// ---------------------------------------------------------------------------
// PostGIS/Martin vector-tile base layer -- Phase 1 of the GIS migration
// (see POSTGIS_TILE_PIPELINE.md). Renders the STATIC railway topology
// (every station + track centreline for this network) as native MapLibre
// vector-tile layers sourced from Martin, which reads them straight out of
// PostGIS. This sits entirely at the MapLibre canvas level, underneath the
// existing GeoOverlay SVG (which stays on top, unchanged, and keeps owning
// everything live: train positions, block/signal colouring, click targets,
// popups). Nothing about GeoOverlay's behaviour changes -- this is a purely
// additive base layer.
//
// If Martin/PostGIS isn't running (e.g. this feature branch checked out
// without the tile pipeline stood up yet), addSource's implicit tile
// fetches just 404/fail silently and the map looks exactly as it did
// before -- there is no hard dependency and no user-facing error.
function PostgisRailLayer({serverId, visible}){
  const map=useMap();
  useEffect(()=>{
    if (!serverId) return undefined;
    let cancelled=false;
    const sourceIds=["rail-tracks-tiles","rail-stations-tiles"];
    const layerIds=["rail-tracks-base","rail-stations-base"];

    const addLayers=()=>{
      if (cancelled || !map.isStyleLoaded()) return;
      // TileJSON `url:` form (rather than a hand-built {z}/{x}/{y} template)
      // is deliberate: MapLibre fetches Martin's own TileJSON document and
      // reads the tile URL template from it, so this code never has to
      // hardcode Martin's URL scheme (which has changed across versions).
      if (!map.getSource("rail-tracks-tiles")) {
        map.addSource("rail-tracks-tiles", { type: "vector", url: "/tiles/railway_tracks" });
      }
      if (!map.getSource("rail-stations-tiles")) {
        map.addSource("rail-stations-tiles", { type: "vector", url: "/tiles/railway_stations" });
      }
      if (!map.getLayer("rail-tracks-base")) {
        map.addLayer({
          id: "rail-tracks-base",
          type: "line",
          source: "rail-tracks-tiles",
          "source-layer": "railway_tracks",
          filter: ["==", ["get", "network_id"], serverId],
          paint: { "line-color": "#3a5568", "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.5, 12, 1.6] },
        });
      }
      if (!map.getLayer("rail-stations-base")) {
        map.addLayer({
          id: "rail-stations-base",
          type: "circle",
          source: "rail-stations-tiles",
          "source-layer": "railway_stations",
          filter: ["==", ["get", "network_id"], serverId],
          paint: {
            "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 1, 12, 3],
            "circle-color": "#3a5568",
          },
        });
      }
    };

    // The map may still be loading its base style (sprite/glyphs) when this
    // mounts. addSource/addLayer must wait for that, same reasoning as the
    // flyTo timing note in FitToStations above.
    if (map.isStyleLoaded()) addLayers();
    else map.once("styledata", addLayers);

    return ()=>{
      cancelled=true;
      layerIds.forEach(id=>{ if (map.getLayer(id)) map.removeLayer(id); });
      sourceIds.forEach(id=>{ if (map.getSource(id)) map.removeSource(id); });
    };
  },[map,serverId]);

  useEffect(()=>{
    const vis = visible ? "visible" : "none";
    ["rail-tracks-base","rail-stations-base"].forEach(id=>{
      if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", vis);
    });
  },[map,visible]);

  return null;
}

function GeoNetworkView({stations,edges,trains,platformOccupancy,junctionSignal,disaster,selectedTrainId,onSelectTrain,selectedEdgeId,onSelectEdge,serverId,mapFocus}){
  const [tilesVisible,setTilesVisible]=useState(true);
  return <NetworkCardShell mapHint="Click a train to inspect/control it · click a track to see its schedule, load & capacity · scroll/drag to pan, use the zoom controls for detail">
    <div className="map-stage geo-map-wrap">
      <MapContainer center={[22.9,78.9]} zoom={5} className="geo-map-container">
        <FitToStations stations={stations} serverId={serverId} mapFocus={mapFocus}/>
        <GeoZoomControls stations={stations}/>
        <PostgisRailLayer serverId={serverId} visible={tilesVisible}/>
        <GeoOverlay stations={stations} edges={edges} trains={trains} platformOccupancy={platformOccupancy}
          junctionSignal={junctionSignal} disaster={disaster} selectedTrainId={selectedTrainId}
          onSelectTrain={onSelectTrain} selectedEdgeId={selectedEdgeId} onSelectEdge={onSelectEdge}
          tilesVisible={tilesVisible}/>
      </MapContainer>
      <button
        className="map-zoom-fit"
        style={{position:"absolute",top:12,right:12,zIndex:500,pointerEvents:"auto"}}
        onClick={()=>setTilesVisible(v=>!v)}
        title="Toggle the PostGIS/Martin vector-tile base layer"
      >{tilesVisible?"TILES: ON":"TILES: OFF"}</button>
    </div>
  </NetworkCardShell>;
}

// =============================================================================
// ENTRY POINT
// =============================================================================
export default function NetworkView({stations=[],edges=[],trains=[],platformOccupancy={},junctionSignal={},disaster={},selectedTrainId,onSelectTrain,selectedEdgeId,onSelectEdge,serverCode="",serverName="",mapFocus=null}){
  const isGeo=stations.some(s=>s.lat||s.lng);
  if(isGeo){
    return <GeoNetworkView stations={stations} edges={edges} trains={trains} platformOccupancy={platformOccupancy}
      junctionSignal={junctionSignal} disaster={disaster} selectedTrainId={selectedTrainId} onSelectTrain={onSelectTrain}
      selectedEdgeId={selectedEdgeId} onSelectEdge={onSelectEdge} serverId={serverCode} mapFocus={mapFocus}/>;
  }
  return <SyntheticNetworkView stations={stations} edges={edges} trains={trains} platformOccupancy={platformOccupancy}
    junctionSignal={junctionSignal} disaster={disaster} selectedTrainId={selectedTrainId} onSelectTrain={onSelectTrain}
    selectedEdgeId={selectedEdgeId} onSelectEdge={onSelectEdge}/>;
}
