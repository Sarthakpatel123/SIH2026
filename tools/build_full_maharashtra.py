#!/usr/bin/env python3
from __future__ import annotations
import json, math, os, ssl, sys, urllib.request
from pathlib import Path
from collections import defaultdict, deque
from shapely.geometry import Point, LineString, MultiLineString, shape
from shapely.ops import unary_union, substring
from shapely.strtree import STRtree

SCRIPT_ROOT=Path(__file__).resolve().parents[1]
DATA_CANDIDATES=[SCRIPT_ROOT/'backend'/'app'/'data', SCRIPT_ROOT/'app'/'data']
DATA=next((p for p in DATA_CANDIDATES if p.exists()), DATA_CANDIDATES[0])
DATA.mkdir(parents=True, exist_ok=True)
STATIONS_URL='https://gist.githubusercontent.com/sankalpsharmaa/0c0587f3ae31277411960f70128d682f/raw/india_railway_stations.geojson'
TRACKS_URL='https://gist.githubusercontent.com/sankalpsharmaa/0c0587f3ae31277411960f70128d682f/raw/railway_network.geojson'
BOUNDARY=DATA/'maharashtra.geojson'; OUT=DATA/'maharashtra_full.json'; REPORT=DATA/'maharashtra_build_report.json'
SRC_STATIONS=DATA/'maharashtra_source_stations.geojson'; SRC_TRACKS=DATA/'maharashtra_source_tracks.geojson'

GRID=100000.0
STATION_TOL_DEG=0.02
JUNCTION_ATTACH_DEG=0.0012
ENDPOINT_BRIDGE_KM=0.15

def fetch(url,path):
    req=urllib.request.Request(url,headers={'User-Agent':'Rail-Twin/2.0'})
    with urllib.request.urlopen(req,context=ssl.create_default_context(),timeout=120) as r, open(path,'wb') as f:
        while True:
            c=r.read(1024*1024)
            if not c: break
            f.write(c)

def haversine(a,b):
    lon1,lat1=a; lon2,lat2=b; r=6371.0088
    p1,p2=math.radians(lat1),math.radians(lat2); dp=math.radians(lat2-lat1); dl=math.radians(lon2-lon1)
    h=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*r*math.asin(math.sqrt(h))

def geom_length_km(coords): return sum(haversine(a,b) for a,b in zip(coords,coords[1:]))

def line_parts(g):
    if g.geom_type=='LineString': yield g
    elif g.geom_type=='MultiLineString': yield from g.geoms

def snap_line(g): return LineString([(round(x*GRID)/GRID,round(y*GRID)/GRID) for x,y in g.coords])

def key_xy(x,y): return (round(x*GRID),round(y*GRID))

def kind_for(name):
    n=name.lower()
    if any(x in n for x in ('junction',' jn','jn ','central','cant')): return 'hub'
    if any(x in n for x in ('terminal','terminus','cst','csmt')): return 'city'
    if any(x in n for x in ('yard','goods')): return 'yard'
    return 'city'

def platforms_for(name):
    n=name.lower()
    if any(x in n for x in ('junction',' jn','jn ','central','terminal','cant')): return 4
    if 'halt' in n: return 1
    return 2

def station_features(raw):
    out=[]
    for f in raw.get('features',[]):
        p=f.get('properties') or {}; g=f.get('geometry')
        if not g or g.get('type')!='Point': continue
        code=(p.get('code') or p.get('ref') or '').strip(); name=(p.get('name') or code).strip()
        if not code or code.startswith(('XX-','YY-')): continue
        out.append((code,name,tuple(g['coordinates'][:2]),p))
    return out

def boundary_geom(raw):
    polys=[shape(f['geometry']) for f in raw.get('features',[]) if (f.get('properties') or {}).get('st_nm')=='Maharashtra']
    if not polys: raise RuntimeError('Maharashtra polygon not found')
    return unary_union(polys)

def components(adj,nodes):
    seen=set(); cs=[]
    for u in nodes:
        if u in seen: continue
        q=[u]; seen.add(u); c=[]
        while q:
            x=q.pop(); c.append(x)
            for y in adj.get(x,()):
                if y not in seen: seen.add(y); q.append(y)
        cs.append(c)
    return sorted(cs,key=len,reverse=True)

def main():
    import tempfile
    with tempfile.TemporaryDirectory(prefix='rail-twin-mh-') as td:
        td=Path(td); sp=td/'stations.geojson'; tp=td/'tracks.geojson'
        fetch(STATIONS_URL,sp); fetch(TRACKS_URL,tp)
        stations_raw=json.load(open(sp,encoding='utf-8')); tracks_raw=json.load(open(tp,encoding='utf-8'))
        boundary=boundary_geom(json.load(open(BOUNDARY,encoding='utf-8')))
        seen={}
        for code,name,xy,p in station_features(stations_raw):
            if boundary.covers(Point(xy)) and code not in seen: seen[code]=dict(code=code,name=name,xy=xy,props=p)
        inside=list(seen.values()); print('Stations inside:',len(inside))
        raw_lines=[]
        for f in tracks_raw.get('features',[]):
            g=f.get('geometry')
            if not g or g.get('type') not in ('LineString','MultiLineString'): continue
            for part in line_parts(shape(g)):
                if not part.is_empty and part.length and part.intersects(boundary): raw_lines.append(snap_line(part))
        if not raw_lines: raise RuntimeError('No rail geometries intersect Maharashtra')
        print('Raw rail fragments:',len(raw_lines))

        # Node all true line intersections, while snapping near-identical vertices.
        noded=unary_union(raw_lines)
        segments=[g for g in line_parts(noded) if not g.is_empty and g.length>0]
        print('Noded rail segments:',len(segments))

        # Bridge only very small endpoint gaps. This is deliberately conservative.
        endpoints=[]
        for i,g in enumerate(segments):
            endpoints += [(i,Point(g.coords[0])),(i,Point(g.coords[-1]))]
        etree=STRtree([p for _,p in endpoints]); bridges=[]; used=set()
        for k,(i,p) in enumerate(endpoints):
            if k in used: continue
            best=None
            for ci in etree.query(p.buffer(0.002)):
                ci=int(ci)
                if ci==k: continue
                j,q=endpoints[ci]
                if j==i or ci in used: continue
                d=haversine((p.x,p.y),(q.x,q.y))
                if d<=ENDPOINT_BRIDGE_KM and (best is None or d<best[0]): best=(d,ci,q)
            if best:
                _,ci,q=best; bridges.append(LineString([p,q])); used|={k,ci}
        if bridges:
            print('Conservative endpoint bridges:',len(bridges))
            noded=unary_union(segments+bridges)
            segments=[g for g in line_parts(noded) if not g.is_empty and g.length>0]
        print('Final track segments:',len(segments))

        tree=STRtree(segments)
        # Candidate rail segments for each station. At a true junction, keep every
        # segment whose closest point lies within a tight local cluster; this lets
        # one station attach to multiple branches without inventing long links.
        memberships=defaultdict(list)
        station_segment_hits={}
        for s in inside:
            pt=Point(s['xy']); idxs=tree.query(pt.buffer(STATION_TOL_DEG))
            cand=[]
            for raw_idx in idxs:
                idx=int(raw_idx); line=segments[idx]; d=line.distance(pt)
                if d<=STATION_TOL_DEG:
                    pos=line.project(pt); pp=line.interpolate(pos); cand.append((d,idx,pos,pp))
            if not cand:
                # Avoid STRtree.nearest here entirely. Shapely 2.x changed the
                # return shape of nearest/query_nearest across releases (scalar
                # index vs. one-item arrays/lists). The Maharashtra build has a
                # modest number of noded segments, so a deterministic geometric
                # fallback is both safer and cheap: choose the actual closest
                # source segment by distance. This also guarantees that the
                # station is attached to the rail geometry, never to an arbitrary
                # list/index representation.
                ni, line = min(enumerate(segments), key=lambda pair: pair[1].distance(pt))
                pos=line.project(pt)
                cand=[(line.distance(pt),ni,pos,line.interpolate(pos))]
            cand.sort(key=lambda x:x[0]); bestd=cand[0][0]
            # Keep candidates close to the best projection point. Parallel double
            # tracks can both survive; distant nearby lines cannot.
            bestpt=cand[0][3]
            chosen=[c for c in cand if c[0]<=bestd+JUNCTION_ATTACH_DEG and c[3].distance(bestpt)<=JUNCTION_ATTACH_DEG]
            # hard cap prevents a station sitting in a dense yard from attaching to many unrelated ways
            chosen=chosen[:6]
            station_segment_hits[s['code']]=chosen
            for d,idx,pos,pp in chosen: memberships[idx].append((pos,s['code']))

        # Build an explicit topology graph with station nodes inserted into rail segments.
        # Every edge geometry is a substring of source rail geometry or a conservative bridge.
        graph=defaultdict(set); geom_edges={}
        station_point={s['code']:Point(s['xy']) for s in inside}
        segment_station_nodes=defaultdict(list)
        for idx, arr in memberships.items():
            line=segments[idx]
            for pos,code in arr: segment_station_nodes[idx].append((pos,code))

        def add_edge(a,b,coords):
            if a==b or len(coords)<2: return
            k=tuple(sorted((a,b))); length=geom_length_km(coords)
            if length<0.02: return
            if k not in geom_edges or length>geom_edges[k][0]: geom_edges[k]=(length,coords)
            graph[a].add(b); graph[b].add(a)

        # Segment each source track piece at every station projection.
        for idx,line in enumerate(segments):
            arr=sorted(segment_station_nodes.get(idx,[]), key=lambda x:x[0])
            compact=[]; last=None
            for pos,code in arr:
                if last is not None and abs(pos-last)<1e-9: continue
                compact.append((pos,code)); last=pos
            cuts=[(0.0,'__track_start__'),(line.length,'__track_end__')]+compact
            cuts.sort(key=lambda x:x[0])
            for (p1,n1),(p2,n2) in zip(cuts,cuts[1:]):
                a=n1 if not n1.startswith('__') else f'v:{idx}:start'
                b=n2 if not n2.startswith('__') else f'v:{idx}:end'
                seg=substring(line,p1,p2)
                add_edge(a,b,[[float(x),float(y)] for x,y in seg.coords])

        # Canonicalize track endpoint nodes that are geometrically identical.
        # Rebuild graph after collapsing endpoint keys and all station-attach nodes.
        # First map synthetic endpoint nodes to coordinate keys.
        node_coord={}
        for idx,line in enumerate(segments):
            node_coord[f'v:{idx}:start']=key_xy(*line.coords[0]); node_coord[f'v:{idx}:end']=key_xy(*line.coords[-1])
        # Replace endpoints by canonical coordinate node names.
        cg=defaultdict(set); ce={}
        for (a,b),(length,coords) in geom_edges.items():
            aa=a if not a.startswith('v:') else 'x:'+':'.join(map(str,node_coord[a]))
            bb=b if not b.startswith('v:') else 'x:'+':'.join(map(str,node_coord[b]))
            if aa==bb: continue
            k=tuple(sorted((aa,bb)))
            if k not in ce or length>ce[k][0]: ce[k]=(length,coords)
            cg[aa].add(bb); cg[bb].add(aa)
        graph,geom_edges=cg,ce

        # Collapse the physical rail graph to station-to-station edges by walking
        # through non-station topology nodes. Junctions remain branch points.
        station_ids={s['code'] for s in inside}
        station_nodes=set(station_ids)
        out_edges={}
        for s in station_ids:
            if s not in graph: continue
            for first in list(graph[s]):
                prev=s; cur=first; path=[]; visited=set()
                while True:
                    if (prev,cur) in visited: break
                    visited.add((prev,cur))
                    k=tuple(sorted((prev,cur)))
                    if k not in geom_edges: break
                    path.append(geom_edges[k][1])
                    if cur in station_nodes:
                        coords=[]
                        for part in path:
                            if not coords: coords.extend(part)
                            else:
                                if coords[-1]!=part[0]: coords.append(part[0])
                                coords.extend(part[1:])
                        if cur!=s:
                            eid=f'MH-{min(s,cur)}-{max(s,cur)}'
                            length=geom_length_km(coords)
                            if length>=0.05 and (eid not in out_edges or length>out_edges[eid]['length']):
                                out_edges[eid]={'id':eid,'from_id':min(s,cur),'to_id':max(s,cur),'length':length,'capacity':1,'geometry':coords,'geometry_source':'rail_source','freight_only':False,'max_load':210.0}
                        break
                    nxt=[x for x in graph.get(cur,()) if x!=prev]
                    if not nxt: break
                    # At a non-station junction, explore each branch independently.
                    # The outer loop only starts from station nodes, so here choose a
                    # deterministic branch; additional branches are handled when their
                    # upstream station is encountered. To preserve branches with a
                    # junction between two stations, we need BFS below.
                    if len(nxt)>1:
                        # branch exploration from this point
                        stack=[(s,cur,prev,list(path),set(visited))]
                        while stack:
                            ss,uu,pp,ppath,pvis=stack.pop()
                            options=[z for z in graph.get(uu,()) if z!=pp]
                            for zz in options:
                                kk=tuple(sorted((uu,zz)))
                                if kk not in geom_edges or (uu,zz) in pvis: continue
                                np=ppath+[geom_edges[kk][1]]; nv=set(pvis); nv.add((uu,zz))
                                if zz in station_nodes:
                                    coords=[]
                                    for part in np:
                                        if not coords: coords.extend(part)
                                        else:
                                            if coords[-1]!=part[0]: coords.append(part[0])
                                            coords.extend(part[1:])
                                    eid=f'MH-{min(ss,zz)}-{max(ss,zz)}'; length=geom_length_km(coords)
                                    if ss!=zz and length>=0.05 and (eid not in out_edges or length>out_edges[eid]['length']): out_edges[eid]={'id':eid,'from_id':min(ss,zz),'to_id':max(ss,zz),'length':length,'capacity':1,'geometry':coords,'geometry_source':'rail_source','freight_only':False,'max_load':210.0}
                                else:
                                    stack.append((ss,zz,uu,np,nv))
                        break
                    prev,cur=cur,nxt[0]

        edge_list=list(out_edges.values())
        adj=defaultdict(set)
        for e in edge_list: adj[e['from_id']].add(e['to_id']); adj[e['to_id']].add(e['from_id'])
        final_stations=[]
        for s in inside:
            if s['code'] in adj:
                lon,lat=s['xy']; final_stations.append({'id':s['code'],'name':s['name'],'x':0.0,'y':0.0,'lat':float(lat),'lng':float(lon),'kind':kind_for(s['name']),'platforms':platforms_for(s['name'])})
        deg={s:len(adj.get(s,set())) for s in [x['id'] for x in final_stations]}
        comps=components(adj,[x['id'] for x in final_stations])
        report={'source_station_records_inside_boundary':len(inside),'graph_stations':len(final_stations),'graph_edges':len(edge_list),'track_segments':len(segments),'station_multi_segment_candidates':sum(1 for v in station_segment_hits.values() if len(v)>=2),'connected_components':len(comps),'largest_component_stations':len(comps[0]) if comps else 0,'degree_0':sum(d==0 for d in deg.values()),'degree_1':sum(d==1 for d in deg.values()),'degree_2':sum(d==2 for d in deg.values()),'degree_3_plus':sum(d>=3 for d in deg.values()),'small_components':[len(c) for c in comps[:20]],'note':'Topology reconstructed from noded rail geometry; stations inserted into source rail segments; no synthetic long-distance edges.'}
        print(json.dumps(report,indent=2))
        if report['degree_3_plus']==0: raise RuntimeError('Topology QA failed: zero junctions')
        if report['graph_edges'] < len(final_stations)-1 and report['connected_components'] > 1:
            print('WARNING: graph remains disconnected; source geometry contains separate components. No fake links added.')
        payload={'id':'maharashtra_full','name':'Maharashtra Rail Network — Full Geographic Build','code':'MH-FULL','region':'Maharashtra','source':'Railway station and rail-network GeoJSON; topology reconstructed from source geometry','stations':final_stations,'edges':edge_list}
        json.dump(payload,open(OUT,'w',encoding='utf-8'),ensure_ascii=False,separators=(',',':'))
        json.dump(report,open(REPORT,'w',encoding='utf-8'),indent=2)
        srcs={'type':'FeatureCollection','features':[f for f in stations_raw.get('features',[]) if f.get('geometry') and f['geometry'].get('type')=='Point' and boundary.covers(Point(f['geometry']['coordinates'][:2]))]}
        srct={'type':'FeatureCollection','features':[f for f in tracks_raw.get('features',[]) if f.get('geometry') and shape(f['geometry']).intersects(boundary)]}
        json.dump(srcs,open(SRC_STATIONS,'w',encoding='utf-8')); json.dump(srct,open(SRC_TRACKS,'w',encoding='utf-8'))
        print('Wrote',OUT)
if __name__=='__main__': main()
