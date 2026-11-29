# Unified Main Network

The application now runs with exactly one registered simulation network: `india_full`.

## Current behavior
- No regional simulation engines are registered.
- No regional server/zone selector is shown in the UI.
- Station search is station-only and always opens the unified India network.
- Search focus is preserved when entering the control dashboard.
- The existing `/ws/state` static + delta optimization remains enabled.
- The existing `/ws/world` static + delta feed now contains only the main network.

Regional network source modules are intentionally left in the repository but are not registered or instantiated. They can be partitioned and re-enabled later after the national model is complete.
