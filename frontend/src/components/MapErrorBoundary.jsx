import { Component } from "react";

// Wraps the map screens (IndiaMap / NetworkView) so that if something inside
// MapLibre's rendering or event handling ever throws -- a corrupted sprite
// atlas, a dropped WebGL context, a bad tile response -- the operator sees a
// recoverable message instead of a frozen or black screen. "Reset view"
// unmounts and remounts the map subtree, which forces MapLibreCompat to
// create a fresh maplibregl.Map instance.
export default class MapErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, message: "", stack: "" };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, message: error?.message || String(error), stack: error?.stack || "" };
  }

  componentDidCatch(error, info) {
    console.error("Map view crashed, recovered by boundary:", error, info);
  }

  handleReset = () => {
    this.setState({ hasError: false, message: "", stack: "" });
  };

  render() {
    if (this.state.hasError) {
      return (
        <div
          className="map-error-fallback"
          style={{
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            gap: "12px",
            height: "100%",
            width: "100%",
            padding: "24px",
            textAlign: "center",
          }}
        >
          <strong>Map view hit a problem and stopped.</strong>
          <span style={{ opacity: 0.8, fontSize: "0.9em" }}>
            This is usually a dropped tile/sprite request, not lost data --
            everything else keeps running.
          </span>
          {this.state.message && (
            <code style={{ fontSize: "0.8em", opacity: 0.7, maxWidth: "600px", wordBreak: "break-word" }}>
              {this.state.message}
            </code>
          )}
          <button onClick={this.handleReset}>Reset view</button>
        </div>
      );
    }
    return this.props.children;
  }
}
