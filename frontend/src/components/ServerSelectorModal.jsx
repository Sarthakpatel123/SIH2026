import { useState, useEffect, useMemo } from "react";
import {
  Server, X, Activity, Cpu, Box, CheckCircle2, ShieldAlert, Search,
  ArrowRight, Wifi, MapPinned, Zap, RefreshCw
} from "lucide-react";
import { api } from "../api";

export default function ServerSelectorModal({ isOpen, onClose, currentServerId, onServerSwitched }) {
  const [servers, setServers] = useState([]);
  const [loading, setLoading] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [selectedId, setSelectedId] = useState(currentServerId || "sector_alpha");
  const [query, setQuery] = useState("");
  const [region, setRegion] = useState("ALL");
  const [error, setError] = useState(null);

  const fetchServers = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getServers();
      if (data?.servers) {
        setServers(data.servers);
        if (data.active_server_id) setSelectedId(data.active_server_id);
      }
    } catch (e) {
      setError("Failed to fetch server registry: " + e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isOpen) {
      fetchServers();
      setQuery("");
      setRegion("ALL");
    }
  }, [isOpen]);

  useEffect(() => {
    if (currentServerId) setSelectedId(currentServerId);
  }, [currentServerId]);

  useEffect(() => {
    const onKey = (event) => event.key === "Escape" && isOpen && onClose?.();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen, onClose]);

  const regions = useMemo(() => [
    "ALL",
    ...new Set(servers.map((server) => server.region_tag).filter(Boolean)),
  ], [servers]);

  const filteredServers = useMemo(() => {
    const normalized = query.trim().toLowerCase();
    return servers.filter((server) => {
      const matchesRegion = region === "ALL" || server.region_tag === region;
      const haystack = [server.name, server.code, server.region_tag, server.description]
        .filter(Boolean).join(" ").toLowerCase();
      return matchesRegion && (!normalized || haystack.includes(normalized));
    });
  }, [servers, query, region]);

  const selectedServer = servers.find((server) => server.id === selectedId);

  const handleSelect = async (serverId) => {
    if (serverId === currentServerId) return;
    setSwitching(true);
    setError(null);
    try {
      const res = await api.selectServer(serverId);
      if (res.ok) {
        setSelectedId(serverId);
        onServerSwitched?.(serverId);
        onClose?.();
      } else {
        setError(res.error || "Server connection rejected.");
      }
    } catch (e) {
      setError(e.message);
    } finally {
      setSwitching(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div className="server-modal-backdrop" onClick={onClose}>
      <div className="server-modal-dialog" onClick={(e) => e.stopPropagation()}>
        <div className="server-modal-header">
          <div className="server-modal-title">
            <div className="server-title-orb"><Server size={19} /></div>
            <div>
              <div className="server-title-eyebrow"><span className="live-dot"></span> CONTROL NETWORK · LIVE REGISTRY</div>
              <h3>SELECT OPERATIONAL SECTOR</h3>
              <p>Choose a simulation realm. Switching reloads topology, fleet state and routing constraints.</p>
            </div>
          </div>
          <button className="server-modal-close" onClick={onClose} title="Close"><X size={18} /></button>
        </div>

        {error && (
          <div className="server-modal-alert"><ShieldAlert size={14} /><span>{error}</span></div>
        )}

        <div className="server-browser-toolbar">
          <div className="server-search-box">
            <Search size={14} />
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search sector, code or region…" autoFocus />
            {query && <button onClick={() => setQuery("")} aria-label="Clear search"><X size={12} /></button>}
          </div>
          <div className="server-region-filters">
            {regions.map((item) => (
              <button key={item} className={region === item ? "active" : ""} onClick={() => setRegion(item)}>{item}</button>
            ))}
          </div>
          <button className="server-refresh-btn" onClick={fetchServers} disabled={loading} title="Refresh registry">
            <RefreshCw size={13} className={loading ? "spin" : ""} /> REFRESH
          </button>
        </div>

        <div className="server-summary-row">
          <div><strong>{filteredServers.length}</strong><span>VISIBLE SECTORS</span></div>
          <div><strong>{servers.length}</strong><span>REGISTERED</span></div>
          <div><strong>{servers.filter((s) => s.id === currentServerId).length}</strong><span>ACTIVE LINK</span></div>
          {selectedServer && (
            <div className="server-summary-selected"><span>STAGED</span><strong>{selectedServer.code}</strong><ArrowRight size={12} /></div>
          )}
        </div>

        <div className="server-modal-body">
          {loading && servers.length === 0 ? (
            <div className="server-modal-loading"><div className="server-pulse-spinner"></div><span>SCANNING REGIONAL RAIL NETWORKS…</span></div>
          ) : filteredServers.length === 0 ? (
            <div className="server-empty-state"><Search size={24} /><strong>NO SECTORS MATCH</strong><span>Try another search or region filter.</span></div>
          ) : (
            <div className="server-cards-grid">
              {filteredServers.map((srv) => {
                const isActive = srv.id === currentServerId;
                const isTargetSelected = srv.id === selectedId;
                return (
                  <article
                    key={srv.id}
                    className={`server-card ${isActive ? "active-server" : ""} ${isTargetSelected ? "target-selected" : ""}`}
                    onClick={() => setSelectedId(srv.id)}
                  >
                    <div className="server-card-status-line">
                      <span className={isActive ? "status-live" : "status-ready"}><i className="server-status-dot"></i>{isActive ? "ACTIVE LINK" : "READY"}</span>
                      {isTargetSelected && <span className="staged-label">STAGED</span>}
                    </div>
                    <div className="server-card-top">
                      <div className="server-identity-group">
                        <span className="server-icon-badge">{srv.icon || "🌐"}</span>
                        <div>
                          <div className="server-code-tag">{srv.code} <span>·</span> {srv.region_tag}</div>
                          <h4 className="server-name-text">{srv.name}</h4>
                        </div>
                      </div>
                      <div className="server-ping-badge"><span className="ping-dot"></span>{srv.ping_ms} ms</div>
                    </div>

                    <p className="server-desc-text">{srv.description}</p>

                    <div className="server-specs-row">
                      <div className="spec-item"><Activity size={12} /><span><b>{srv.stations_count}</b> HUBS</span></div>
                      <div className="spec-item"><Cpu size={12} /><span><b>{srv.tracks_count}</b> TRACKS</span></div>
                      <div className="spec-item"><Box size={12} /><span><b>{srv.active_trains ?? srv.total_trains ?? 10}</b> TRAINS</span></div>
                    </div>

                    {srv.cargo_options && (
                      <div className="server-cargo-preview">
                        <span>FREIGHT PROFILE</span>
                        <div className="cargo-tags-wrap">
                          {srv.cargo_options.slice(0, 3).map((c, i) => <span key={i} className="cargo-mini-tag">{c}</span>)}
                          {srv.cargo_options.length > 3 && <span className="cargo-mini-tag">+{srv.cargo_options.length - 3}</span>}
                        </div>
                      </div>
                    )}

                    <div className="server-action-row">
                      {isActive ? (
                        <div className="server-active-pill"><CheckCircle2 size={13} /><span>CURRENTLY CONNECTED</span></div>
                      ) : (
                        <button className="server-connect-btn" disabled={switching} onClick={(e) => { e.stopPropagation(); handleSelect(srv.id); }}>
                          <Zap size={12} /> {switching && isTargetSelected ? "ESTABLISHING LINK…" : "CONNECT TO SECTOR"} <ArrowRight size={12} />
                        </button>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>

        <div className="server-modal-footer">
          <div className="server-footer-note"><Wifi size={12} /><span>Switching preserves simulation safety and recalculates fleet routes.</span></div>
          <button className="server-footer-close-btn" onClick={onClose}>CLOSE BROWSER</button>
        </div>
      </div>
    </div>
  );
}
