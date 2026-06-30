# Traffic Simulator Data Flow Pipeline Analysis

## Overview
The fog-traffic-simulator generates traffic metrics during SUMO simulation, stores them in CSV/JSON format, and serves them to a web dashboard. This document traces the complete data pipeline.

---

## 1. METRICS GENERATION (During Simulation)

### Location: `fog_simulator.py` - `TrafficSimulator.run()`

#### Collection Points:
**Per-Simulation-Step** (every 1 simulated second in SUMO):
```python
# Lines ~450-500
vehicle_ids  = traci.vehicle.getIDList()
n_vehicles   = len(vehicle_ids)
total_waiting = sum(
    traci.lane.getLastStepHaltingNumber(lane)
    for jid in self.fog_nodes
    for lane in traci.trafficlight.getControlledLanes(jid)
)
total_speed = sum(traci.vehicle.getSpeed(vid) for vid in vehicle_ids)

# Extended metrics
halting_ratio = total_waiting / max(n_vehicles, 1)
fuel_proxy = speed_variance * 0.1
total_travel_time += n_vehicles  # vehicle-seconds
```

**Per-Interval Aggregation** (every 30 simulated seconds `STATS_INTERVAL = 30`):
- Accumulates waiting vehicles across all steps in interval
- Calculates average speed across interval
- Records throughput (vehicles that completed journey)
- Number of active vehicles

#### Field Structure in `{mode}_stats.csv`:
```csv
mode,sim_time,steps,total_waiting,avg_waiting,avg_speed_sum,avg_speed,wall_elapsed,throughput,n_vehicles
cloud,30,30,175,5.83,340.01,11.33,0.59,0,40
cloud,60,30,1278,42.6,126.76,4.23,1.25,19,21
```

**Key Metrics:**
- `sim_time`: Simulation timestamp (seconds) at end of interval
- `avg_waiting`: Average halting vehicles in this interval = `total_waiting / steps`
- `avg_speed`: Average velocity (m/s) in this interval
- `throughput`: Vehicles that completed journey in this interval
- `n_vehicles`: Current active vehicle count
- `wall_elapsed`: Real elapsed time (for performance profiling)

#### Control Decision Latency:

**Fog Mode** (adaptive, per junction):
```python
# Lines ~495+
node.apply_decision(lat)  # Called every simulation step
lat = random.uniform(2, 10)  # FOG_LATENCY_MS = (2, 10)ms
```

**Cloud Mode** (centralized, batch):
```python
# Lines ~500-503
if step % 60 == 0:  # Every 60 steps
    lat = random.uniform(200, 600)  # CLOUD_LATENCY_MS = (200, 600)ms
```

Latencies stored in `{mode}_latencies.csv`:
```csv
sim_step,latency_ms
0,5.234
1,8.901
...
```

---

## 2. METRICS STORAGE (File System)

### Log Files Saved After Simulation (`_save_logs()` method, lines ~550-620):

#### `{mode}_stats.csv`
- **Purpose**: Time-series of aggregated traffic metrics
- **Frequency**: 1 row per 30 simulated seconds
- **Rows**: Total simulation duration ÷ 30 (e.g., 900s → 30 rows)
- **Columns**: 9 fields (mode, sim_time, steps, total_waiting, avg_waiting, avg_speed_sum, avg_speed, wall_elapsed, throughput, n_vehicles)

#### `{mode}_latencies.csv`
- **Purpose**: Per-decision latency measurements
- **Frequency**: 1 row per decision (every step in fog mode, every 60 steps in cloud)
- **Columns**: 2 fields (sim_step, latency_ms)

#### `{mode}_decisions.json` (Fog only)
```json
[
  {
    "sim_step": 0,
    "junction": "A0A1",
    "queue": 5,
    "duration": 25,
    "latency_ms": 5.234,
    "emergency": false
  }
]
```

#### `{mode}_meta.json` (Summary metadata)
```json
{
  "mode": "cloud",
  "seed": 42,
  "duration": 900,
  "timestamp": "2026-03-25T22:41:32",
  "total_intervals": 30,
  "avg_latency_ms": 362.49,
  "min_latency_ms": 206.562,
  "max_latency_ms": 595.164,
  "emergency_preemptions": 0,
  "total_travel_time_veh_s": 22666.0,
  "fuel_consumption_proxy": 1067.93,
  "avg_congestion_index": 1.868,
  "sim_params": { ... }
}
```

---

## 3. DASHBOARD DATA SERVING (`serve_dashboard.py`)

### Live Data Pipeline

#### Endpoint: `/live.json`

**Function**: `_build_live_payload()` (lines ~60-140)

**Algorithm**:
```python
1. Read latest {mode}_stats.csv for each mode (cloud, fog)
2. If stats exist, calculate:
   - avg_waiting = mean of all avg_waiting values in CSV
   - max_waiting = max of all avg_waiting values in CSV
   - avg_speed = mean of all avg_speed values in CSV
   - total_throughput = max throughput value found
   - n_vehicles = last row's n_vehicles value

3. For latency stats:
   - Read {mode}_meta.json for average/min/max latencies
   - Calculate fog latency reduction vs cloud

4. Build queue_labels (x-axis): [30, 60, 90, 120, ...] from sim_time column
5. Build queue_series (y-axis): [5.83, 42.6, 43.0, ...] from avg_waiting column

6. Aggregate into single JSON response
```

**Example Output** (`/live.json`):
```json
{
  "source": "live",
  "simulation_metrics": {
    "cloud": {
      "avg_waiting_vehicles": 42.15,
      "max_waiting_vehicles": 62.0,
      "avg_speed_ms": 2.84,
      "total_throughput": 48.0,
      "n_vehicles": 28.0
    },
    "fog": {
      "avg_waiting_vehicles": 15.32,
      "max_waiting_vehicles": 51.0,
      "avg_speed_ms": 5.42,
      "total_throughput": 48.0,
      "n_vehicles": 28.0
    },
  },
  "latency_stats": {
    "fog_avg_latency_ms": 8.365,
    "cloud_avg_latency_ms": 246.218,
    "latency_reduction_pct": 96.6
  },
  "queue_labels": [30, 60, 90, 120, ...],
  "queue_series": {
    "cloud": [5.83, 42.6, 43.0, ...],
    "fog": [2.1, 15.3, 18.5, ...],
  },
  "radar_labels": ["Avg Queue", "Peak Queue", "Active Vehicles", "Throughput"],
  "radar_datasets": {
    "cloud": [42.15, 62.0, 28.0, 48.0],
    "fog": [15.32, 51.0, 28.0, 48.0],
  },
  "sim_params": { "grid_size": 3, "vehicle_count": 600, ... },
  "improvements": { ... },
  "recommendations": [ ... ],
  "efficiency_score": 0.0
}
```

---

## 4. DASHBOARD RENDERING (`dashboard/index.html`)

### Data Fetch & Display Cycle

**Initial Load**:
```javascript
// Line ~1875-1878
fetch('/report.json')
  .then(r => r.json())
  .then(data => { data._source = 'real'; populate(data); })
  .catch(() => { DEMO._source = 'demo'; populate(DEMO); });
```

**Live Update Loop** (every 5 seconds):
```javascript
// Line ~1881-1895
function refreshLiveData() {
  fetch('/live.json')
    .then(r => r.json())
    .then(data => { data._source = 'real'; populate(data); })
    .catch(() => { /* keep current render */ });
}
setInterval(refreshLiveData, 5000);
```

**Data Population** (`populate(data)` function):
1. Extracts `simulation_metrics` → Displays in metric cards
2. Extracts `queue_series` + `queue_labels` → Line chart (waiting vehicles over time)
3. Extracts `radar_datasets` → Radar chart (4-metric comparison)
4. Extracts `sim_params` → Info panel
5. Extracts `improvements` & `recommendations` → Performance section

---

## 5. WHY METRICS APPEAR CONSISTENT

### Root Causes:

#### **A. Static CSV Data Between Simulations**
- Each simulation run creates snapshot CSV files
- **Until a NEW simulation runs**, the CSV files remain unchanged
- `/live.json` reads the same CSV rows each time → same aggregations
- Example: `cloud_stats.csv` has 30 rows from 0-900s. Browser refresh at different times reads same 30 rows.

#### **B. Dashboard Refresh ≠ Simulation Progression**
- Browser refresh (`F5` or refresh button) calls `/live.json`
- This reads existing CSV files, **NOT** new simulation data
- Metrics only change when:
  1. New simulation runs and generates new CSV files
  2. Simulation is actively running (updating CSV in real-time)

#### **C. No Real-Time Simulation Counter**
- The `sim_time` column (30, 60, 90, ..., 900) is **hardcoded** from the last simulation run
- Virtual time doesn't advance outside of active simulation
- Each refresh aggregates from the same frozen dataset

#### **D. Aggregated Metrics Are Deterministic**
```python
# Same input CSV → same output
avg_waiting = sum(all_waiting_values) / count(all_waiting_values)
#           = (5.83 + 42.6 + 43.0 + ... ) / 30
#           = ALWAYS same value
```

---

## 6. DATA FLOW DIAGRAM

```
┌─────────────────────────────────────────────────────────────────┐
│ 1. SIMULATION LAYER (fog_simulator.py)                           │
├─────────────────────────────────────────────────────────────────┤
│  SUMO TraCI Loop (every 1 sim-second)                            │
│  ├─ Read: vehicle IDs, speeds, halting vehicles                  │
│  ├─ Aggregate across 30 intervals                                │
│  └─ Accumulate metrics into dictionaries                         │
│                                                                   │
│  Every 30 sim-seconds:                                           │
│  ├─ Flush interval_data → self.stats[] list                      │
│  └─ Log: "avg_waiting: 42.6, avg_speed: 4.23"                   │
│                                                                   │
│  Simulation End:                                                 │
│  └─ _save_logs() writes to file system                           │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ 2. FILE SYSTEM STORAGE (logs/ directory)                         │
├─────────────────────────────────────────────────────────────────┤
│  cloud_stats.csv          │  30 rows (30s intervals × 900s)      │
│  ├─ Column: sim_time      │ [30, 60, 90, ..., 900]              │
│  ├─ Column: avg_waiting   │ [5.83, 42.6, 43.0, ...]             │
│  ├─ Column: avg_speed     │ [11.33, 4.23, 0.24, ...]            │
│  └─ Column: throughput    │ [0, 19, 1, ...]                     │
│                                                                   │
│  fog_stats.csv            │  Same structure, different values    │
│                                                                   │
│  {mode}_meta.json         │  Summary: avg_latency_ms, duration   │
│  {mode}_latencies.csv     │  Per-step latency samples            │
│  {mode}_decisions.json    │  Per-junction control decisions      │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ 3. FLASK SERVER (serve_dashboard.py)                             │
├─────────────────────────────────────────────────────────────────┤
│  HTTP GET /live.json                                             │
│  └─ _build_live_payload():                                       │
│     ├─ Read cloud_stats.csv → extract rows                       │
│     ├─ Read fog_stats.csv → extract rows                         │
│     ├─ Calculate aggregations:                                   │
│     │  └─ avg_waiting = MEAN(avg_waiting column)                 │
│     │  └─ max_waiting = MAX(avg_waiting column)                  │
│     │  └─ avg_speed = MEAN(avg_speed column)                     │
│     │  └─ throughput = MAX(throughput column)                    │
│     ├─ Read {mode}_meta.json for latencies                       │
│     └─ Return JSON: simulation_metrics + queue_series            │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ 4. BROWSER DASHBOARD (dashboard/index.html)                      │
├─────────────────────────────────────────────────────────────────┤
│  User opens http://127.0.0.1:5000/                               │
│                                                                   │
│  Initial Load:                                                   │
│  ├─ fetch('/report.json') [static analysis output]               │
│  └─ populate(data) → render cards, charts                        │
│                                                                   │
│  Every 5 seconds:                                                │
│  ├─ fetch('/live.json') [read latest CSV]                        │
│  ├─ populate(data) → update charts, metrics                      │
│  └─ Display: avg_waiting, avg_speed, throughput, latency         │
│                                                                   │
│  Charts:                                                         │
│  ├─ Line Chart: queue_labels [30,60,90,...] vs queue_series      │
│  ├─ Radar Chart: 4-metric comparison                             │
│  └─ Metric Cards: aggregated simulation_metrics                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## 7. METRIC CONSISTENCY EXAMPLE

### Scenario: User runs simulation, refreshes dashboard multiple times

**Simulation Run** (t=0):
- `python fog_simulator.py --mode both --duration 900`
- Executes for ~15 seconds (wall time)
- Writes: `cloud_stats.csv` (30 rows), `fog_stats.csv` (30 rows), metadata
- Completes

**First Dashboard Refresh** (t=15s):
```python
# _build_live_payload() reads from CSV:
cloud_rows = pd.read_csv("cloud_stats.csv")  # 30 rows
avg_waiting_cloud = cloud_rows["avg_waiting"].mean() = 42.15
max_waiting_cloud = cloud_rows["avg_waiting"].max() = 62.0

# Returns JSON
```

**Second Dashboard Refresh** (t=20s):
```python
# Exact same CSV file still exists
cloud_rows = pd.read_csv("cloud_stats.csv")  # SAME 30 rows
avg_waiting_cloud = cloud_rows["avg_waiting"].mean() = 42.15  # SAME
```

**Result**: Same metrics appear consistently until next simulation runs.

---

## 8. DATA PERSISTENCE

### When Does Data Change?
1. **New simulation starts**: `fog_simulator.py` runs → new CSV files written
2. **Analysis script runs**: `python analysis/analyse.py` → generates `report.json`
3. **Manual file edits**: Direct CSV/JSON modification (unlikely)

### When Does Data NOT Change?
1. ✗ Browser refreshes
2. ✗ Dashboard auto-refresh loops (same CSV read)
3. ✗ Time delay between refreshes
4. ✗ Server restart (CSV files persist)

---

## 9. SUMMARY TABLE

| Component | Input | Process | Output | Update Freq |
|-----------|-------|---------|--------|-------------|
| **SUMO Simulation** | TraCI data | Aggregate per 30s | self.stats list | Every 30s |
| **fog_simulator.py** | self.stats | _save_logs() | {mode}_stats.csv | Once/run |
| **serve_dashboard.py** | CSV files | Read + aggregate | /live.json | On-request |
| **Dashboard.html** | /live.json | fetch() + populate() | UI charts | Every 5s |

---

## 10. ANSWERING YOUR QUESTIONS

### Q1: How is traffic data generated and stored during simulation?

**Generated**: Every 1 SUMO simulation step, TraCI calls extract vehicle metrics:
- Halting vehicles per lane
- Speed per vehicle
- Aggregated into 30-second intervals

**Stored**: Every 30 sim-seconds, interval data appended to CSV:
```python
self.stats.append({
    "mode": "cloud",
    "sim_time": 30,
    "avg_waiting": 5.83,
    "avg_speed": 11.33,
    "throughput": 0,
    ...
})
```

At simulation end, CSV file written with all accumulated rows.

### Q2: How does dashboard read and serve this data on refresh?

**Read Process**:
```
Browser refresh → /live.json → serve_dashboard.py
  ├─ open cloud_stats.csv
  ├─ iterate all rows
  ├─ calculate mean(avg_waiting), max(avg_waiting)
  └─ return JSON
```

**Serve Method**: Flask `@app.route("/live.json")` returns aggregated JSON with simulation_metrics and time-series data.

### Q3: Why do same metrics appear consistently?

**Answer**: CSV files are frozen snapshots from a single simulation run. Until new simulation executes:
- `_read_stats_rows("cloud")` reads the same 30 rows
- `mean()` of same rows = same answer
- Dashboard refresh loops without new data source

**Consistency is by design**: Ensures reproducibility and lets users analyze completed simulations.

---

## Recommendations for Real-Time Updates

To achieve live-updating metrics:
1. **During-simulation persistence**: Flush CSV incrementally (every 10 sim-seconds, not at end)
2. **Continuous monitoring mode**: Add `--monitor` flag to keep simulation running
3. **Separate log streaming**: Use WebSocket for live metric push instead of pull
4. **File watchers**: Monitor CSV modification time and only re-read if changed

