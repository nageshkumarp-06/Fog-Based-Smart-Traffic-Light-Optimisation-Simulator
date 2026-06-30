# Full Project Demo Script

Use this script when you want to present the entire fog-traffic-simulator project end to end. It is organized in the same order the project runs in practice: environment check, network generation, simulation, analysis, dashboard, deployment, and optional cloud upload.

## 1. Opening Statement

"This project is an intelligent traffic simulation system built around SUMO, TraCI, fog computing, and a web dashboard. The same traffic scenario can be run in cloud mode and fog mode so we can compare latency, queue buildup, speed, throughput, and emergency handling."

"The full pipeline starts with environment validation, then builds the SUMO network, runs the simulations, analyzes the results, and finally serves the data through a dashboard or uploads the logs to cloud storage."

## 2. Project Flow at a Glance

"The project is designed as a pipeline. First, the network is generated. Next, the simulator runs cloud and fog control policies. Then the analysis script converts logs into charts and reports. After that, the dashboard serves the outputs in a browser. Optional helper scripts can package the service, check the environment, or upload logs to AWS, Azure, or GCP."

## 3. Environment Check Module

### `check_environment.py`

"`detect_sumo_home()` looks for a valid SUMO installation. It checks `SUMO_HOME`, then searches for `sumo` and `sumo-gui` on the path, and finally checks common Windows install directories. If a valid tools folder exists, it reports SUMO as available."

"`main()` prints the workspace location, the Python executable, and a pass/fail status for each required Python package. If packages are missing, it tells the user to install `requirements.txt` before running the rest of the project."

### Demo line

"I usually start with this step so I can confirm the local machine is ready before generating files or launching SUMO."

## 4. Network Generation Module

### `build_network.py`

"This file generates the SUMO world itself. It builds the grid network, writes detectors, creates routes and flows, writes the SUMO config, and saves a summary of the generated components."

"`_node_id(row, col, grid_size)` converts a grid position into a SUMO-style node ID such as `A0` or `B1`. It is the naming helper used throughout the network generator."

"`_get_all_edges(grid_size)` enumerates all non-internal edges in the grid by connecting neighboring nodes horizontally and vertically."

"`_get_routes_for_grid(grid_size)` creates route definitions that travel left-to-right, right-to-left, bottom-to-top, top-to-bottom, diagonal, and loop patterns through the grid. This gives the simulator traffic from different directions instead of a single straight path."

"`run_netgenerate(grid_size, block_length, lanes_per_dir, speed_kmh)` calls SUMO's `netgenerate` tool to produce the actual network file. It then reads the generated network to discover the traffic-light junctions."

"`_get_tl_junctions()` parses the generated network XML and returns the junction IDs that are traffic lights."

"`_get_controlled_lanes(net_root, junc_id)` returns the incoming lanes controlled by a given junction. That is later used to place detectors and understand congestion near intersections."

"`_get_lane_length(net_root, lane_id)` looks up the length of a lane so the detector can be placed near the stop line."

"`write_detectors(junctions, detector_dist=10)` writes induction-loop detectors for every approach lane. These detectors create the data that later helps measure queue formation and vehicle activity."

"`generate_routes(grid_size, vehicle_count, vehicle_types, duration, scenario)` writes the route file and traffic flows. It adapts the flow rates for default, peak-hour, and emergency scenarios, and it assigns the chosen vehicle types across the generated routes."

"`generate_sumocfg(duration, include_scene_objects=False)` writes the main SUMO configuration file. It points SUMO to the network, route, and additional files, and it defines the simulation time range and processing settings."

"`write_scene_components(grid_size, block_length)` creates extra visual objects for the SUMO GUI, such as decorative shapes and map landmarks. It is only needed when you want a richer visualization."

"`write_component_summary(junctions, params)` saves a JSON summary of the generated network, including junction counts, edge counts, lane counts, detector counts, and vehicle-type information."

"`_indent(elem, level=0)` is a small XML formatting helper so the generated files are easier to read."

"`build_all(params)` is the master builder. It merges default values with user-supplied parameters, generates the network, detectors, routes, SUMO config, junction list, and summary files, and returns the results for the rest of the pipeline."

"`main()` is the standalone command-line entry point for building the network without running the full simulation pipeline."

### Demo line

"This module is the foundation of the project because every later step depends on the files it writes."

## 5. Core Simulator Module

### `fog_simulator.py`

"This is the main simulation engine. It starts SUMO, discovers the traffic lights, installs a four-phase program, creates fog controllers, runs the control loop, and saves logs and metadata."

"`_detect_sumo_home()` finds the local SUMO installation so the program can decide whether to use real TraCI or the stub version."

"`calculate_latency_ms(distance_km, is_fog=False)` computes latency from distance. Fog uses a smaller base latency and cloud uses a larger one, so the simulation can demonstrate the real difference between local and remote control."

"`discover_tl_junctions()` asks TraCI for all traffic-light IDs in the active SUMO network."

"`build_tl_state_string(n_links, phase)` converts an abstract phase name like `NS_G` into the actual signal string SUMO expects."

"`install_4phase_program(junc_id)` builds a four-phase program for a specific junction and installs it into SUMO."

"The `FogNode` class represents one local fog controller per junction."

"`FogNode.__init__(junction_id)` stores the junction ID and prepares a decision history."

"`FogNode.get_queue_length()` counts the halted vehicles on all controlled lanes so the controller knows how busy the intersection is."

"`FogNode.has_emergency_vehicle()` checks whether any waiting vehicle is marked as an emergency vehicle."

"`FogNode.decide_green_duration()` converts the queue length into a green-time decision. Small queues get short extensions, large queues get longer ones, and the maximum is capped."

"`FogNode.apply_decision(latency_ms)` is the actual action step. It applies emergency pre-emption if needed, otherwise it adjusts the current green phase duration, then records the decision in the log."

"The `TrafficSimulator` class controls the full run."

"`TrafficSimulator.__init__()` stores the mode, seed, GUI preference, duration, fog and cloud distance settings, and all metric containers."

"`TrafficSimulator._sumo_cmd()` builds the SUMO command line, including the config file, random seed, output files, and GUI flags."

"`TrafficSimulator._init_nodes()` discovers the junctions and creates a `FogNode` for each one, then installs the four-phase program everywhere."

"`TrafficSimulator._get_queue_vehicles()` collects a small, dashboard-friendly sample of vehicles currently waiting near the queue edge."

"`TrafficSimulator._save_queue_snapshot()` writes the current queue state to JSON so the dashboard can show live queue snapshots."

"`TrafficSimulator.run()` is the heart of the simulation. It starts SUMO, steps the simulation forward, collects waiting vehicles and speeds, computes extended metrics such as congestion and fuel proxy, saves queue snapshots, applies fog decisions every step or cloud decisions every 60 steps, aggregates interval statistics every 30 seconds, and saves the final results when the simulation ends."

"`TrafficSimulator._new_interval()` creates a clean accumulation object for the next 30-second reporting window."

"`TrafficSimulator._save_logs()` writes all outputs after the run: stats CSV, latency CSV, fog decisions JSON, and the summary metadata JSON."

"`main()` is the command-line entry point. It parses `--mode`, `--gui`, `--seed`, `--duration`, and `--allow-concurrent`, then runs cloud, fog, or both modes under a lock so simultaneous runs do not overwrite the same files."

### Demo line

"When I explain this module, I focus on the difference between centralized cloud control and local fog control, because that is the main research question of the project."

## 6. Pipeline Orchestration Module

### `run_simulation.py`

"This is the top-level orchestrator for the whole project. It asks for parameters, builds the network, runs the simulations, analyzes the results, computes recommendations, launches integrations, and starts the dashboard."

"`print_banner()` displays a startup banner so the CLI feels like a single workflow rather than unrelated scripts."

"`prompt_int(prompt, default, min_val, max_val)` validates integer input from the user."

"`prompt_choice(prompt, choices, default)` asks the user to choose one option from a fixed list."

"`prompt_vehicle_types()` lets the user select which vehicle categories to include in the simulation."

"`collect_parameters_interactive()` gathers grid size, lane count, road length, speed limit, density, vehicle types, duration, seed, and scenario from the user through prompts."

"`collect_parameters_auto(args)` does the same thing from CLI arguments for non-interactive runs."

"`run_pipeline(params, launch_dashboard=True)` is the main orchestrator. It saves the parameters, calls `build_all()` to generate SUMO files, configures the stub if real SUMO is unavailable, runs cloud and fog simulations, calls the analysis step, builds the performance report, runs the parallel integrations, prints a summary, and launches the dashboard server."

"`_configure_stub(params)` configures the TraCI stub when real SUMO is not installed so the rest of the project can still execute."

"`_run_analysis()` runs the analysis script as a subprocess so charts and report files are produced automatically after the simulation."

"`_generate_performance_report(params)` loads the metrics from the cloud and fog outputs, computes improvement percentages, and produces a recommendation summary."

"`_print_terminal_summary(report)` prints the final results in the terminal in a human-readable form."

"`_launch_dashboard()` starts the dashboard service or opens the browser, depending on the configured environment."

"`main()` is the user-facing entry point that chooses between interactive mode and auto mode, then hands control to `run_pipeline()`."

### Demo line

"This file is the easiest way to demonstrate the full project because it ties the separate modules into one runnable story."

## 7. Analysis Module

### `analysis/analyse.py`

"This module turns raw simulation logs into charts, summaries, and a machine-readable report."

"`load_stats()` reads the interval statistics CSV files for cloud and fog and combines them into one DataFrame."

"`load_latencies()` loads the per-mode latency logs."

"`load_fog_decisions(mode='fog')` reads the fog decision JSON file and converts it into a DataFrame."

"`load_meta()` loads the summary metadata JSON files for each mode."

"`compute_metrics(df, meta)` calculates the main comparison metrics, including average waiting vehicles, maximum waiting, average speed, throughput, latency, and emergency pre-emption count."

"`compute_latency_stats(latencies)` summarizes fog and cloud latency ranges and computes the percentage reduction achieved by fog."

"`plot_waiting_over_time(df)` draws the queue-length trend across simulation time."

"`plot_speed_comparison(df)` compares average vehicle speed between cloud and fog."

"`plot_latency_comparison(latency)` visualizes the decision latency difference between fog nodes and cloud servers."

"`plot_congestion_heatmap(fog_df)` shows which fog intersections experienced higher average queue lengths."

"`plot_model_comparison(df)` places waiting and speed side by side for cloud vs fog."

"`plot_throughput(df)` compares how many vehicles completed their trips in each mode."

"`export_report(metrics, latency)` writes `report.json`, which is the dashboard-friendly summary consumed by the web UI."

"`print_summary(metrics, latency)` prints the comparison table in the terminal."

"The script section at the bottom loads the data, computes metrics, generates charts, exports the report, and prints the summary."

### Demo line

"This module is what turns the simulation from a technical run into a result-driven experiment."

## 8. Dashboard Server Module

### `serve_dashboard.py`

"This Flask app serves the dashboard, exposes JSON endpoints, streams live logs, and can launch the full simulation pipeline from the browser."

"`_clear_log_queue()` removes buffered log messages."

"`_reset_runtime_state(clear_logs=False)` resets the dashboard's simulation state back to idle."

"`_sim_log(msg)` normalizes log messages, stores them in memory, extracts telemetry when possible, and pushes them into the live log queue."

"`StreamToLogger` is a small file-like adapter that redirects subprocess output into the dashboard log stream."

"`_run_streamed_subprocess(cmd, cwd=None, prefix='')` runs a child process and streams its output live to the UI."

"`_has_stats_data()` checks whether any mode has interval statistics available."

"`_run_simulation_thread(params)` is the background worker that builds the network, configures the stub, runs cloud and fog simulations, and updates the shared dashboard state."

"`_generate_perf_report(params)` creates a performance summary from the generated logs and writes it for the dashboard."

"`_run_ifogsim_background()` launches the Java/iFogSim comparison in the background."

"`_run_cloud_upload_background(params)` launches the cloud upload job in the background if upload is enabled."

"`_safe_float(value, default=0.0)` converts raw values into safe numeric values for JSON output."

"`_read_stats_rows(mode)` reads the stats CSV rows for a specific mode."

"`_read_meta(mode)` reads the mode-specific metadata JSON file."

"`_build_live_payload()` assembles a live view of the current simulation, including metrics, status, and summary fields."

"`index()` serves the dashboard HTML."

"`health()` returns a simple health-check JSON response for deployment checks."

"`report()` serves the combined report JSON, merging saved data and live simulation state."

"`live_report()` returns only the live simulation payload."

"`params()` returns the simulation parameters used for the run."

"`performance()` returns the generated performance report."

"`ifogsim_data()` reads and summarizes the iFogSim comparison CSV."

"`ifogsim_summary()` returns the human-readable iFogSim summary text."

"`charts(filename)` serves chart files from the analysis output directory."

"`static_files(filename)` serves files from the logs directory."

"`run_simulation()` starts a full simulation from the web UI using POSTed parameters."

"`stop_simulation()` requests the background simulation to stop and finalize the comparison output."

"`sim_status()` returns the current state, phase, progress, and recent log lines."

"`sim_logs()` streams the log feed as server-sent events."

"`not_found(e)` and `server_error(e)` return JSON error responses for the most common HTTP failures."

### Demo line

"This module is the bridge between the command-line simulator and the browser-based dashboard."

## 9. Parallel Integration Module

### `pipeline_jobs.py`

"This file runs the post-simulation integrations in parallel, which keeps the pipeline efficient."

"`_emit(logger, message)` sends a log line to the caller if a logger was provided."

"`_tail_lines(text, limit=12)` keeps only the last few lines of long command output so summaries stay readable."

"`_read_ifogsim_summary()` parses the text summary produced by the Java comparison run."

"`run_ifogsim_job(params, logger=None)` compiles and runs the Java/iFogSim scenario and returns a structured result."

"`run_cloud_upload_job(params, logger=None)` uploads logs to the selected cloud provider when auto-upload is enabled."

"`write_pipeline_manifest(params, jobs)` writes a JSON manifest that records the parameters and results of all parallel jobs."

"`run_parallel_integrations(params, logger=None)` launches the iFogSim job and the cloud-upload job in a thread pool and returns the job results plus the manifest path."

### Demo line

"This module is useful when I want to explain that the project does not stop at simulation; it also prepares comparison jobs and deployment artifacts."

## 10. Demo Data Generator

### `generate_demo_data.py`

"This script creates realistic mock logs when SUMO is not available. That means the analysis and dashboard can still be demonstrated even on a machine without the full simulator."

"`gaussian_noise(base, sigma)` creates non-negative random values around a base level."

"`traffic_pattern(t, peak1=1800, peak2=3000, width=400)` generates a double-peak rush-hour demand curve."

"`gen_stats(mode)` writes cloud or fog interval statistics that match the structure of the real simulator logs."

"`gen_fog_decisions()` writes fog decision records that match the shape of the real fog output."

"The script body calls both stats generators and then prints the next steps for analysis and dashboard viewing."

### Demo line

"This is the fallback path for demonstrations when SUMO cannot be run locally."

## 11. Log Upload Module

### `cloud/upload_logs.py`

"This module uploads simulation logs and analysis files to cloud storage."

"`collect_files()` gathers the CSV, JSON, XML, PNG, and log files that should be uploaded."

"`make_blob_key(local_path, base_dir)` creates a timestamped cloud object key so the uploaded files stay grouped by run."

"`upload_aws(bucket)` uploads the collected files to an AWS S3 bucket."

"`upload_azure(container, connection_string)` uploads the files to Azure Blob Storage."

"`upload_gcp(bucket_name)` uploads the files to Google Cloud Storage."

"The command-line section picks the provider and calls the correct upload function."

### Demo line

"This is the final sharing step if the logs need to be stored outside the local machine."

## 12. Deployment Helper

### `deploy_dashboard.py`

"This is a convenience wrapper around the dashboard server and upload script."

"`run_server()` starts the Flask dashboard in the foreground."

"`run_upload(provider, bucket, container, connection_string)` uploads the logs after deployment."

"`main()` parses the deployment flags, starts the server, and optionally triggers cloud upload."

### Demo line

"I use this file when I want one command that starts the dashboard and optionally performs cloud publishing."

## 13. WSGI Entry Points

### `application.py` and `wsgi.py`

"`application.py` simply re-exports the Flask application object from `serve_dashboard.py` as `application`."

"`wsgi.py` imports that `application` symbol so the project can be served by a WSGI-compatible host."

### Demo line

"These files are deployment adapters; they do not add logic, but they make the dashboard easier to host."

## 14. Test and Demonstration Script

### `test_distance_latency.py`

"`calculate_latency_ms(distance_km, is_fog=False)` repeats the same distance-based latency formula used by the simulator."

"The rest of the script prints a comparison table for several cloud and fog distance scenarios so the latency advantage is easy to explain without running a full simulation."

### Demo line

"This script is ideal when I want to show the latency model in isolation."

## 15. TraCI Stub Module

### `traci_stub.py`

"This is the fallback implementation used when real SUMO is not available. It mirrors the TraCI API closely enough that the rest of the code can run without major changes."

"`FatalTraCIError` and `TraCIException` define the exceptions expected by the simulator."

"`_generate_junctions(grid_size)` and `_generate_edges(grid_size)` create a fake road network for the stub connection."

"`configure(grid_size=3, vehicle_count=200)` initializes the stub simulation state."

"`FakeConnection`, `FakeLaneGetter`, `FakeVehicleGetter`, `FakeTrafficLight`, `FakeSimulation`, and `FakeVehicleType` provide the data and behaviors that the simulator expects from TraCI."

"`start(sumo_cmd=None, **kwargs)`, `close()`, `isLoaded()`, `step(step_length=1.0)`, `simulationStep(step_length=1.0)`, and `getConnection()` expose the same basic control functions as TraCI."

"`LazyConnection` defers initialization until the stub is actually used."

"`Phase`, `Logic`, `TrafficLightDomain`, `VehicleDomain`, `EdgeDomain`, `LaneDomain`, and `SimulationDomain` mirror the main TraCI domain objects so the rest of the simulator can keep the same call patterns whether it is using real SUMO or the stub."

### Demo line

"The stub is what makes the project portable and demo-friendly."

## 16. End-to-End Demonstration Order

"If I demonstrate the whole project live, I would present it in this order:"

1. "Run `check_environment.py` to confirm SUMO and Python dependencies."
2. "Run `build_network.py` or `run_simulation.py` to generate the SUMO files."
3. "Run `fog_simulator.py` through the pipeline to produce cloud and fog logs."
4. "Run `analysis/analyse.py` to generate charts and the report JSON."
5. "Open the dashboard through `serve_dashboard.py` or `deploy_dashboard.py`."
6. "Use `pipeline_jobs.py` integrations if iFogSim comparison or cloud upload is part of the demo."
7. "Use `generate_demo_data.py` only if SUMO is missing and I still need sample outputs."
8. "Use `test_distance_latency.py` when I want to explain the latency formula in isolation."

## 17. Closing Script

"In summary, this project demonstrates a complete fog-computing traffic-control workflow. The network builder creates the simulation world, the simulator makes cloud and fog decisions, the analysis layer turns raw logs into results, the dashboard presents those results interactively, and the deployment utilities make it easy to run, share, and upload the output. The core idea is simple: keeping the control decision close to the intersection reduces latency and improves traffic behavior."
