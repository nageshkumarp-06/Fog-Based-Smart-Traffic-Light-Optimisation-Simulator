# Fog Traffic Simulator Demo Script

Use this as a speaking script when demonstrating `fog_simulator.py` end to end. It is written in presentation order so you can walk from setup to runtime behavior to outputs.

## 1. Opening Overview

"This program simulates smart traffic-light control using two approaches: cloud and fog computing. In cloud mode, traffic-light decisions are centralized and modeled with higher latency. In fog mode, each intersection makes decisions locally, so the response is faster. The simulator can also run both modes back to back so we can compare them fairly using the same seed and duration."

"The goal is not only to run a traffic simulation, but to measure the effect of location-aware control, queue buildup, latency, and emergency pre-emption."

## 2. File Purpose

"The main file, `fog_simulator.py`, is the entry point for the whole simulation. It connects to SUMO through TraCI if real SUMO is available, otherwise it falls back to a stub so the project can still run in a development environment."

"From there, it discovers the traffic-light junctions, installs a four-phase signal program, creates fog nodes for each junction, runs the simulation loop, records metrics, and saves output files for analysis."

## 3. Start-Up and Environment Detection

"The first function is `_detect_sumo_home()`. Its job is to locate the SUMO installation. It checks the `SUMO_HOME` environment variable first, then looks for the `sumo` or `sumo-gui` executables on the system, and finally checks common Windows install paths. If it finds a valid SUMO folder, it stores that path and makes the SUMO tools available to Python."

"After that, the script decides whether to use real SUMO or the fallback stub. If SUMO is available, it imports `traci` and `sumolib`. If not, it switches to `traci_stub`. That design makes the file portable for demos and grading, because the code can still be explained even without a full SUMO installation."

## 4. Global Configuration

"The script then defines its paths and constants. `BASE_DIR`, `CFG_DIR`, and `LOGS_DIR` tell the program where to find the SUMO configuration and where to write output. `STATS_INTERVAL`, `MIN_GREEN`, `MAX_GREEN`, and `YELLOW_DURATION` define the traffic-light policy."

"There is also a latency model. Cloud control has a larger base latency, fog control has a much smaller base latency, and both use a distance-based formula through `calculate_latency_ms()`. That function is important because it makes the comparison realistic: closer control should respond faster."

## 5. Latency Calculation

"`calculate_latency_ms(distance_km, is_fog=False)` is a small but central function. It computes latency as a base time plus distance multiplied by a network speed factor. If the call is for fog, it uses the fog base latency; otherwise it uses the cloud base latency."

"This function supports the main concept of the project: fog is local and fast, while cloud is farther away and slower."

## 6. Traffic-Light Setup Helpers

"`discover_tl_junctions()` asks TraCI for the list of traffic-light IDs that exist in the running SUMO network. It sorts them and logs the result. This means the simulator does not depend on hard-coded junction names; it adapts to whatever network is loaded."

"`build_tl_state_string(n_links, phase)` converts a phase name like `NS_G` or `EW_Y` into the actual signal state string that SUMO expects. It splits the links into two halves and assigns green, yellow, or red depending on the phase. In practice, this is what maps the abstract policy to the physical signal layout."

"`install_4phase_program(junc_id)` uses those phase strings to build a proper four-phase signal program for each junction. It creates the phase objects, wraps them in a TraCI logic object, and installs that logic at the junction. That replaces the default always-on program with something the simulator can actually control."

## 7. FogNode Class

"The `FogNode` class represents one fog controller attached to one traffic-light junction. Each instance stores the junction ID and a list of decisions made at that junction."

"`__init__(junction_id)` simply records which intersection this node controls."

"`get_queue_length()` scans the controlled lanes and counts halting vehicles. This gives the local congestion level that the fog controller reacts to. If TraCI reports an error, the function fails safely and returns the current total collected so far."

"`has_emergency_vehicle()` checks whether any vehicle of type `emergency` is waiting on the controlled lanes. This is the pre-emption logic: emergency vehicles should override normal queue-based timing."

"`decide_green_duration()` turns queue length into a green-time decision. If the queue is empty, it returns the minimum green. As the queue grows, it increases the duration in steps, and for very large queues it caps the result at `MAX_GREEN`. This is the adaptive policy in fog mode."

"`apply_decision(latency_ms)` is the action function. It first measures the decision time, then checks for emergency vehicles. If there is one, it immediately forces phase 0 and extends green to `MAX_GREEN`. If there is no emergency, it computes the normal duration and, if the current phase is a green phase, updates the phase duration accordingly. It then logs the decision with the simulation time, queue size, duration, latency, and whether an emergency was involved."

## 8. TrafficSimulator Class

"The `TrafficSimulator` class is the main runtime controller. It owns the mode, seed, GUI flag, simulation duration, fog nodes, metrics, and output lists."

"`__init__()` prepares everything needed for a run: it stores the mode, configures GUI behavior, sets the cloud and fog distance parameters used by the latency model, and initializes the statistics containers."

### 8.1 `_sumo_cmd()`

"`_sumo_cmd()` builds the command used to launch SUMO. It chooses `sumo` or `sumo-gui`, passes the config file, seed, tripinfo and summary output locations, and optional GUI flags like `--delay` or `--quit-on-end`. This function is the bridge between the Python controller and the SUMO engine."

### 8.2 `_init_nodes()`

"`_init_nodes()` runs right after SUMO starts. It discovers all traffic-light junctions, creates one `FogNode` per junction, and installs the four-phase program at each one. In other words, it converts a generic road network into a controllable simulation with local decision makers."

### 8.3 `_get_queue_vehicles()`

"`_get_queue_vehicles()` collects detailed vehicle information for the queue-facing part of the UI. It scans all vehicles, filters the ones on the queue-related edges, and returns a compact list of IDs, types, speeds, edges, and lanes. The result is limited to nine vehicles so the dashboard stays readable."

### 8.4 `_save_queue_snapshot()`

"`_save_queue_snapshot()` writes the current queue state to `queue_snapshot.json`. This is a lightweight snapshot for dashboards or debugging, and it includes the real simulation time, the mode, and the current queued vehicles."

## 9. Main Simulation Loop

"The heart of the program is `run()`. It logs the selected mode, seed, duration, GUI setting, and the exact SUMO command before anything starts. Then it launches SUMO, initializes the fog nodes, and enters the simulation loop."

"Each loop iteration represents one simulation step. The first thing it does is check whether the user requested a stop. Then it advances SUMO by one step and handles clean shutdown if SUMO closes or if the user interrupts the run."

"Inside the loop, the simulator collects per-step metrics. It reads the active vehicle IDs, counts vehicles, calculates the total waiting vehicles across all controlled lanes, and sums vehicle speeds. These values are accumulated into `interval_data` so the program can later compute averages over a 30-second reporting window."

"The loop also computes extended metrics. It tracks a congestion sample from the halting ratio, estimates fuel usage using speed variance as a proxy, and accumulates total travel time in vehicle-seconds. Those metrics help show that the simulator is not only timing signals, but also measuring traffic quality."

"Every five steps, it saves a queue snapshot. That gives the dashboard or log analysis a periodic view of the traffic queue without needing to inspect every single step manually."

"Then comes the control decision. In fog mode, every fog node makes a local decision every step. The simulator computes a fog latency using `calculate_latency_ms()`, adds a small random jitter for realism, and passes that latency into `node.apply_decision()`. Each latency is recorded so the fog-vs-cloud comparison stays visible."

"In cloud mode, the simulator behaves differently. It does not control every intersection every step. Instead, it simulates a centralized decision cycle every 60 steps, assigns a cloud latency, adds jitter, and stores the result. The latency is measured as a metric; it is not used to pause the program."

"At every 30-second interval, the simulator flushes the accumulated metrics into `self.stats`. It calculates average waiting time, average speed, wall-clock elapsed time, throughput, and active vehicle count. This is the main time-series output used later for charts and comparison."

"At the end, if the final interval is only partially filled, it still stores that partial record so the last segment of the simulation is not lost."

## 10. Result Collection and Saving

"`_new_interval()` creates a clean metrics container for the next reporting window. It resets waiting, speed, throughput, and timing fields so each interval is independent."

"`_save_logs()` is the final persistence step. It writes four kinds of outputs. First, it saves interval statistics to `{mode}_stats.csv`. Second, it saves every recorded latency to `{mode}_latencies.csv`. Third, in fog mode, it writes the detailed decision log to `{mode}_decisions.json`. Finally, it creates `{mode}_meta.json`, which summarizes the run with aggregate latency, emergency pre-emption count, travel time, fuel proxy, and congestion index."

"If cloud mode finishes too quickly to produce any latency samples, `_save_logs()` inserts a baseline value so the dashboard does not end up empty. That is a small but important robustness detail."

## 11. Program Entry Point

"The `main()` function is the command-line entry point. It first defines helper functions for reading the lock file and checking whether a process ID is still alive. Those helpers are used by the simulation lock."

"The nested `simulation_lock()` context manager prevents two runs from writing to the same output files at the same time. It creates `simulation.lock`, writes the current process ID into it, and removes stale locks if the recorded process is no longer running. That is what keeps concurrent executions from corrupting the logs."

"Then the argument parser reads the command-line options: mode, GUI on or off, random seed, duration, and whether concurrent runs are allowed. If the mode is `both`, it runs cloud first and then fog so the comparison is consistent."

"For each mode, it creates a `TrafficSimulator` object and calls `run()`. When each run finishes, it prints a completion message pointing to the log folder. If both modes were executed, it also suggests running the analysis script afterward."

## 12. End-to-End Demo Flow

"If I demonstrate this live, the sequence is:"

1. "Start by explaining the concept of cloud vs fog traffic control."
2. "Show how SUMO is detected and how the simulator falls back to the stub if needed."
3. "Point out the four-phase traffic-light setup and how each junction is discovered dynamically."
4. "Explain how a `FogNode` reads queue length and emergency vehicles from TraCI."
5. "Run the simulation and show that fog mode updates every step while cloud mode updates in batches."
6. "Highlight the latency values and how they are derived from distance."
7. "Show the saved output files in the `logs` folder."
8. "Finish by explaining how the CSV and JSON outputs can be used for charts, comparisons, or reporting."

## 13. Short Closing Script

"In summary, this simulator demonstrates how fog computing can improve traffic-light responsiveness by making decisions locally at the intersection. The code separates environment setup, junction discovery, fog decision logic, simulation control, and logging, which makes the behavior easy to test and explain. The final output files let us compare cloud and fog objectively using latency, waiting time, throughput, and congestion metrics."
