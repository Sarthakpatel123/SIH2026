import { Pause, Play, RotateCcw, Sun, Moon } from "lucide-react";
import { api } from "../api";
import { fmtNum } from "../lib/network";

function networkLabel(s) {
  if (s.id === "india_full") return `India, all lines (${fmtNum(s.stations_count)} stations)`;
  return `${(s.name || s.id).split("—")[0].trim()} (demo)`;
}

export default function TopBar({ meta, live, connected, servers, onSelectServer, act, theme, onChooseTheme }) {
  const running = !!live?.running;
  const disabled = !live;
  return (
    <header className="topbar">
      <div className="topbar-brand">
        <span className="wordmark">Rail-Twin</span>
        <label className="network-select">
          <span className="sr-only">Network</span>
          <select
            value={meta?.server_id || ""}
            onChange={(e) => onSelectServer(e.target.value)}
            disabled={!servers.length}
          >
            {!servers.length && <option value="">Connecting…</option>}
            {servers.map((s) => <option key={s.id} value={s.id}>{networkLabel(s)}</option>)}
          </select>
        </label>
      </div>

      <div className="clock" title="Simulated network time">
        <span className="clock-time">{live?.clock || "--:--"}</span>
        <span className="clock-label">network time</span>
      </div>

      <div className="sim-controls">
        <button
          type="button"
          className="btn btn-primary run-btn"
          disabled={disabled}
          onClick={() => act(() => api.setRunning(!running))}
        >
          {running ? <Pause size={15} aria-hidden="true" /> : <Play size={15} aria-hidden="true" />}
          {running ? "Pause" : "Run"}
        </button>
        <div className="segmented" role="group" aria-label="Simulation speed">
          {[1, 2, 5].map((m) => (
            <button
              key={m}
              type="button"
              aria-pressed={live?.speed_mult === m}
              disabled={disabled}
              onClick={() => act(() => api.setSpeed(m))}
              title={`${m} simulated minute${m > 1 ? "s" : ""} per tick`}
            >
              {m}×
            </button>
          ))}
        </div>
        <label className="switch" title="Reroute trains automatically around blocked or congested sections">
          <input
            type="checkbox"
            checked={!!live?.optimization_on}
            disabled={disabled}
            onChange={(e) => act(() => api.setOptimizer(e.target.checked))}
          />
          <span className="switch-track" aria-hidden="true" />
          <span>Auto-routing</span>
        </label>
        <button
          type="button"
          className="btn btn-quiet"
          disabled={disabled}
          onClick={() => act(() => api.reset(), "Simulation reset to the starting timetable.")}
        >
          <RotateCcw size={14} aria-hidden="true" /> Reset
        </button>
      </div>

      <div className="topbar-end">
        <span className={`link-state ${connected ? "is-live" : "is-down"}`} role="status">
          {connected ? "Live" : "Reconnecting…"}
        </span>
        <div className="segmented theme-switch" role="group" aria-label="Colour theme">
          <button type="button" aria-pressed={theme === "light"} onClick={() => onChooseTheme("light")}
            aria-label="Light theme" title="Light theme">
            <Sun size={14} aria-hidden="true" /><span>Light</span>
          </button>
          <button type="button" aria-pressed={theme === "dark"} onClick={() => onChooseTheme("dark")}
            aria-label="Dark theme" title="Dark theme">
            <Moon size={14} aria-hidden="true" /><span>Dark</span>
          </button>
        </div>
      </div>
    </header>
  );
}
