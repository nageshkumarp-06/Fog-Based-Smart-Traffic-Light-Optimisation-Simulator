# Distance-Based Latency Implementation Summary

## Overview
Implemented a distance-based latency model that demonstrates how cloud vs fog latency varies based on deployment distances. When cloud distance > fog distance, fog computing shows clear latency advantages.

## Changes Made

### 1. **Dashboard UI (index.html)**
   - **Cloud Distance (km)** input: Set default to 20 km (remote datacenter)
   - **Fog Distance (km)** input: Set default to 0.5 km (local edge node at intersection)
   - Added helpful hints explaining the distance concept
   - Added "Distance Comparison" preview that updates in real-time

### 2. **JavaScript Calculation (index.html)**
   - Updated `getDistanceEstimate()` function to match backend calculation
   - Formula: `latency_ms = base_latency + (distance_km * network_speed)`
   - Cloud base: 20 ms, Fog base: 2 ms, Network speed: 5 ms/km
   - Added `updateDistancePreview()` listener to show latency estimates as user adjusts distances

### 3. **Backend Latency Model (fog_simulator.py)**
   - Added distance parameters to `TrafficSimulator.__init__`:
     - `self.cloud_distance_km` (from sim_params)
     - `self.fog_distance_km` (from sim_params)
   - Implemented `calculate_latency_ms(distance_km, is_fog)` function:
     - Uses distance-based formula instead of random uniform sampling
     - Includes small jitter (±10%) for realism
   - Modified simulation loop to use distance-based latency instead of fixed ranges

### 4. **Form Integration (dashboard & serve_dashboard.py)**
   - Distance values are collected from form inputs
   - Passed through `/run` endpoint as `cloud_distance_km` and `fog_distance_km`
   - Flow: HTML form → serve_dashboard.py → run_simulation.py → fog_simulator.py

## How It Demonstrates the Concept

### Default Scenario (Typical City)
- Cloud distance: **20 km** (regional datacenter)
- Fog distance: **0.5 km** (local edge node at intersection)

**Result:**
- Cloud latency: 20 + (20 × 5) = **120 ms**
- Fog latency: 2 + (0.5 × 5) = **4.5 ms**
- **Fog is 96.3% faster!**

### User Experimentation
Users can now adjust the distances to see:
- When cloud distance decreases (closer datacenter) → cloud latency decreases
- When fog distance increases (remote edge) → fog latency increases
- The real-world advantage: fog stays consistently fast because it's always local

## Example Scenarios

| Scenario | Cloud Dist | Fog Dist | Cloud Latency | Fog Latency | Winner |
|----------|-----------|---------|---------------|------------|--------|
| Ideal (fog local) | 20 km | 0.5 km | 120 ms | 4.5 ms | **Fog (96% faster)** |
| Cloud very close | 2 km | 0.5 km | 30 ms | 4.5 ms | **Fog (85% faster)** |
| Long distance | 100 km | 1 km | 520 ms | 7 ms | **Fog (99% faster)** |
| Equal distance | 10 km | 10 km | 70 ms | 52 ms | Fog (26% faster) |

## Where to Test

1. **Run the dashboard:**
   ```powershell
   .\start_project.bat
   ```

2. **Adjust the distance inputs in "Scenario Input" section:**
   - Try different cloud and fog distances
   - Watch the "Distance Comparison" preview update
   - See estimated latencies change in real-time

3. **Run a simulation:**
   - Click "Launch Simulation"
   - Compare actual measured latencies with estimates
   - View results in "Latency Gauges" section

4. **Run the test script:**
   ```bash
   python test_distance_latency.py
   ```

## Technical Details

### Latency Formula
```
latency_ms = base_latency + (distance_km × network_speed)

Where:
  - base_latency = infrastructure processing overhead
    - Cloud: 20 ms
    - Fog: 2 ms
  - network_speed = 5 ms/km (fiber optic propagation)
  - distance_km = physical distance in kilometers
```

### Physical Basis
- Fiber optic cable propagates at ~67% speed of light
- 1 km = ~5 microseconds = 5 ms latency
- Cloud datacenters: 10-100+ km away
- Fog nodes (edge): <1 km away (co-located with traffic signals)

## Future Enhancements

- Add visualizations showing distance scenarios on a map
- Include jitter/variance sliders
- Support multiple fog nodes at different distances
- Add network congestion factor
- Include cloud failover latency

---

**Test Result:** Implementation working correctly with up to **99% latency reduction** when using local fog nodes compared to remote cloud computing.
