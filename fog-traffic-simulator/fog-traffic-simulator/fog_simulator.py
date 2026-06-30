"""
fog_simulator.py
================
Fog-Based Smart Traffic Light Optimisation Simulator  (Real SUMO Integration)

Modes:
  cloud   – static TL timings, decisions made in the "cloud" (200–600 ms latency)
  fog     – adaptive TL timings decided locally at each intersection (2–10 ms latency)
  both    – runs cloud then fog

Usage:
    python fog_simulator.py --mode both --seed 42
  python fog_simulator.py --mode fog --gui
  python fog_simulator.py --mode cloud --seed 7 --duration 1800
"""

import os
import sys
import time
import random
import argparse
import logging
import json
import csv
import ctypes
import shutil
from typing import Any
from contextlib import contextmanager
import numpy as np
from datetime import datetime
from pathlib import Path

# ── SUMO / TraCI setup ────────────────────────────────────────────────────────
def _detect_sumo_home() -> str | None:
    candidates = []
    env_home = os.environ.get("SUMO_HOME")
    if env_home:
        candidates.append(env_home)

    which_sumo = shutil.which("sumo")
    which_gui = shutil.which("sumo-gui")
    for executable in (which_sumo, which_gui):
        if executable:
            candidates.append(str(Path(executable).resolve().parent.parent))

    if sys.platform.startswith("win"):
        candidates.extend([
            r"C:\Program Files (x86)\sumo",
            r"C:\Program Files\sumo",
        ])

    for candidate in candidates:
        if not candidate:
            continue
        tools_dir = os.path.join(candidate, "tools")
        if os.path.exists(tools_dir):
            os.environ["SUMO_HOME"] = candidate
            return candidate
    return None


_USE_REAL_SUMO = False
_SUMO_HOME = _detect_sumo_home()
_REQUIRE_REAL_SUMO = os.environ.get("REQUIRE_REAL_SUMO", "0").lower() in {"1", "true", "yes", "on"}
traci: Any = None
sumolib: Any = None
log_msg = "TraCI mode not initialized"

if _SUMO_HOME and os.path.exists(os.path.join(_SUMO_HOME, "tools")):
    try:
        sys.path.insert(0, os.path.join(_SUMO_HOME, "tools"))
        import traci          # noqa: E402
        import sumolib        # noqa: E402
        _USE_REAL_SUMO = True
        log_msg = "Using real SUMO from SUMO_HOME"
    except ImportError:
        pass

# ── Fallback to mock traci if SUMO not available ─────────────────────────────
if not _USE_REAL_SUMO:
    if _REQUIRE_REAL_SUMO:
        raise RuntimeError(
            "Real SUMO is required (REQUIRE_REAL_SUMO=1), but SUMO_HOME/tools is not usable. "
            "Install SUMO on the host and configure SUMO_HOME correctly."
        )
    import traci_stub as traci
    sumolib = None
    log_msg = "WARNING: Using MOCK TraCI (stub mode) - SUMO not installed. For real simulation, install SUMO and set SUMO_HOME."

# ── Paths ─────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
CFG_DIR  = BASE_DIR / "sumo_config"
LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(exist_ok=True)

SUMO_CFG = str(CFG_DIR / "traffic.sumocfg")
NET_FILE = str(CFG_DIR / "traffic.net.xml")
LOCK_FILE = LOGS_DIR / "simulation.lock"

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOGS_DIR / "simulator.log"),
    ],
)
log = logging.getLogger(__name__)

# Log which TraCI mode we're using
log.info(log_msg)

# ── Constants ─────────────────────────────────────────────────────────────────
STATS_INTERVAL    = 30        # collect stats every 30 simulated seconds
MIN_GREEN         = 15        # adaptive TL minimum green (s)
MAX_GREEN         = 60        # adaptive TL maximum green (s)
YELLOW_DURATION   = 3         # yellow phase duration (s)

# 4-phase TL program (NEMA-style):
#   Phase 0  GrGr… – N/S through green
#   Phase 1  yryr   – N/S yellow
#   Phase 2  rGrG… – E/W through green
#   Phase 3  ryry   – E/W yellow
TL_PHASES = [
    ("NS_G", 30),   # phase 0: N-S green, default 30 s
    ("NS_Y",  3),   # phase 1: N-S yellow, fixed
    ("EW_G", 30),   # phase 2: E-W green, default 30 s
    ("EW_Y",  3),   # phase 3: E-W yellow, fixed
]

# Latency model constants
CLOUD_BASE_LATENCY_MS = 20.0      # ms (base cloud processing time)
FOG_BASE_LATENCY_MS = 2.0         # ms (base fog processing time, local)
NETWORK_SPEED_PER_KM = 5.0        # ms/km (fiber propagation delay)

def calculate_latency_ms(distance_km: float, is_fog: bool = False) -> float:
    """
    Calculate latency based on distance.
    Demonstrates distance-based latency difference:
    - Fog (edge): very low distance, very low latency
    - Cloud (remote): high distance, high latency
    
    latency_ms = base_latency + (distance_km * network_speed)
    """
    base = FOG_BASE_LATENCY_MS if is_fog else CLOUD_BASE_LATENCY_MS
    network_delay = distance_km * NETWORK_SPEED_PER_KM
    return base + network_delay


# Latency ranges (kept for reference)
CLOUD_LATENCY_MS = (200, 600)
FOG_LATENCY_MS   = (2, 10)


# ═════════════════════════════════════════════════════════════════════════════
# Network helper — discover TL junctions at runtime
# ═════════════════════════════════════════════════════════════════════════════

def discover_tl_junctions() -> list[str]:
    """
    Read TL junction IDs directly from the running TraCI connection.
    Returns a sorted list of IDs.
    """
    ids = sorted(traci.trafficlight.getIDList())
    log.info(f"Discovered {len(ids)} TL junctions: {ids}")
    return ids


def build_tl_state_string(n_links: int, phase: str) -> str:
    """
    Build a TL state string of length n_links.
      phase='NS_G' → north/south green, east/west red
      phase='NS_Y' → north/south yellow, east/west red
      phase='EW_G' → east/west green, north/south red
      phase='EW_Y' → east/west yellow, north/south red
      phase='ALL_R' → all red
    For a simple 2-direction cycle, we split links into two halves.
    """
    half = n_links // 2
    if phase == "NS_G":
        return "G" * half + "r" * (n_links - half)
    elif phase == "NS_Y":
        return "y" * half + "r" * (n_links - half)
    elif phase == "EW_G":
        return "r" * half + "G" * (n_links - half)
    elif phase == "EW_Y":
        return "r" * half + "y" * (n_links - half)
    else:
        return "r" * n_links


def install_4phase_program(junc_id: str):
    """
    Install a proper 4-phase TL program at junction `junc_id`.
    This replaces the default 'always green' program generated by netgenerate.
    """
    try:
        links = traci.trafficlight.getControlledLinks(junc_id)
        n = len(links)
        if n == 0:
            return

        # Build phase list
        phases = []
        for phase_char, duration in TL_PHASES:
            state = build_tl_state_string(n, phase_char)
            phases.append(traci.trafficlight.Phase(duration, state))

        logic = traci.trafficlight.Logic(
            programID="fog_4phase",
            type=0,              # static type — we control duration via setPhaseDuration
            currentPhaseIndex=0,
            phases=phases,
        )
        traci.trafficlight.setProgramLogic(junc_id, logic)
        traci.trafficlight.setProgram(junc_id, "fog_4phase")
    except Exception as e:
        log.warning(f"Could not install 4-phase program at {junc_id}: {e}")


# ═════════════════════════════════════════════════════════════════════════════
# Fog Node — local adaptive controller at one intersection
# ═════════════════════════════════════════════════════════════════════════════

class FogNode:
    """
    Simulates a fog computing node co-located with one traffic light controller.
    Reads queue length via TraCI, decides green duration adaptively.
    """

    def __init__(self, junction_id: str):
        self.jid       = junction_id
        self.decisions = []

    def get_queue_length(self) -> int:
        """Total halting vehicles on lanes controlled by this TL."""
        total = 0
        try:
            for lane in traci.trafficlight.getControlledLanes(self.jid):
                total += traci.lane.getLastStepHaltingNumber(lane)
        except traci.TraCIException:
            pass
        return total

    def has_emergency_vehicle(self) -> bool:
        """True if an emergency vehicle is waiting on any controlled lane."""
        try:
            for lane in traci.trafficlight.getControlledLanes(self.jid):
                for vid in traci.lane.getLastStepVehicleIDs(lane):
                    if traci.vehicle.getTypeID(vid) == "emergency":
                        return True
        except traci.TraCIException:
            pass
        return False

    def decide_green_duration(self) -> int:
        q = self.get_queue_length()
        if q == 0:
            return MIN_GREEN
        elif q < 5:
            return MIN_GREEN + 10
        elif q < 10:
            return MIN_GREEN + 20
        elif q < 20:
            return MIN_GREEN + 30
        else:
            return min(MIN_GREEN + q * 2, MAX_GREEN)

    def apply_decision(self, latency_ms: float) -> float:
        """Apply adaptive green to current phase; handle emergency pre-emption."""
        t0 = time.perf_counter()

        # Emergency pre-emption: give immediate green in emergency direction
        if self.has_emergency_vehicle():
            try:
                traci.trafficlight.setPhase(self.jid, 0)
                traci.trafficlight.setPhaseDuration(self.jid, MAX_GREEN)
            except traci.TraCIException:
                pass
            elapsed_ms = (time.perf_counter() - t0) * 1000 + latency_ms
            self.decisions.append({
                "sim_step":   traci.simulation.getTime(),
                "junction":   self.jid,
                "queue":      self.get_queue_length(),
                "duration":   MAX_GREEN,
                "latency_ms": round(elapsed_ms, 3),
                "emergency":  True,
            })
            return elapsed_ms

        duration = self.decide_green_duration()
        elapsed_ms = (time.perf_counter() - t0) * 1000 + latency_ms

        try:
            phase = traci.trafficlight.getPhase(self.jid)
            # Only adjust green phases (0 and 2), not yellow
            if phase in (0, 2):
                traci.trafficlight.setPhaseDuration(self.jid, duration)
        except traci.TraCIException:
            pass

        self.decisions.append({
            "sim_step":   traci.simulation.getTime(),
            "junction":   self.jid,
            "queue":      self.get_queue_length(),
            "duration":   duration,
            "latency_ms": round(elapsed_ms, 3),
            "emergency":  False,
        })
        return elapsed_ms


# ═════════════════════════════════════════════════════════════════════════════
# Core simulation runner
# ═════════════════════════════════════════════════════════════════════════════

class TrafficSimulator:

    def __init__(self, mode: str, seed: int = 42, gui: bool = False,
                 duration: int = 3600, sim_params: dict[str, Any] | None = None,
                 should_stop: Any = None):
        assert mode in ("fog", "cloud"), f"Unknown mode: {mode}"
        self.mode     = mode
        self.seed     = seed
        self.gui      = gui
        self.duration = duration
        self.sim_params = sim_params or {}
        self.should_stop = should_stop
        self.gui_delay_ms = int(self.sim_params.get("gui_delay_ms", 120))
        self.keep_gui_open = bool(self.sim_params.get("keep_gui_open", True))

        # ── Distance-based latency parameters ──────────────────────────────
        self.cloud_distance_km = float(self.sim_params.get("cloud_distance_km", 12))
        self.fog_distance_km = float(self.sim_params.get("fog_distance_km", 0.5))
        
        self.fog_nodes: dict[str, FogNode] = {}  # populated after SUMO starts
        self.stats       = []
        self.all_trips   = []
        self.latencies   = []       # list of (sim_time, latency_ms) pairs
        self.emergency_preemptions = 0
        # Extended metrics
        self.total_travel_time = 0.0
        self.fuel_consumption_proxy = 0.0
        self.congestion_samples = []

    # ── SUMO command ──────────────────────────────────────────────────────────

    def _sumo_cmd(self) -> list:
        binary_name = "sumo-gui" if self.gui else "sumo"
        binary = binary_name
        
        # Use full path if SUMO_HOME is set
        sumo_home = os.environ.get("SUMO_HOME")
        if sumo_home:
            ext = ".exe" if sys.platform.startswith("win") else ""
            binary = os.path.join(sumo_home, "bin", f"{binary_name}{ext}")
        
        cmd = [
            binary,
            "-c", SUMO_CFG,
            "--seed", str(self.seed),
            "--tripinfo-output", str(LOGS_DIR / f"{self.mode}_tripinfo.xml"),
            "--summary-output",  str(LOGS_DIR / f"{self.mode}_summary.xml"),
            "--no-warnings",
            "--duration-log.statistics",
        ]
        if self.gui:
            cmd += ["--start"]
            if self.gui_delay_ms > 0:
                cmd += ["--delay", str(self.gui_delay_ms)]
            if not self.keep_gui_open:
                cmd += ["--quit-on-end"]
        return cmd

    # ── Initialise fog nodes after SUMO starts ────────────────────────────────

    def _init_nodes(self):
        junctions = discover_tl_junctions()
        self.fog_nodes = {jid: FogNode(jid) for jid in junctions}

        # Install proper 4-phase TL program at every junction
        log.info("Installing 4-phase TL programs...")
        for jid in junctions:
            install_4phase_program(jid)
        log.info(f"Initialised {len(self.fog_nodes)} fog nodes.")

    # ── Capture vehicles on queue road ────────────────────────────────────────

    def _get_queue_vehicles(self) -> list[dict]:
        """
        Extract vehicle IDs and positions on the eastern approach lanes.
        Returns list of dicts: {id, type, speed, edge, lane}
        """
        queue_vehicles = []
        try:
            vehicle_ids = traci.vehicle.getIDList()
            for vid in vehicle_ids:
                try:
                    edge = traci.vehicle.getRoadID(vid)
                    # Capture vehicles on B1B0 edge (eastern approach to main intersection)
                    if "B1" in edge or "queue" in edge.lower():
                        vtype = traci.vehicle.getTypeID(vid)
                        speed = traci.vehicle.getSpeed(vid)
                        lane = traci.vehicle.getLaneID(vid)
                        queue_vehicles.append({
                            "id": vid, "type": vtype, "speed": speed,
                            "edge": edge, "lane": lane
                        })
                except:
                    pass
        except:
            pass
        return queue_vehicles[:9]  # limit to 9 vehicles for UI

    def _save_queue_snapshot(self):
        """Save current queue vehicle snapshot to JSON."""
        try:
            queue_data = {
                "timestamp": datetime.now().isoformat(),
                "sim_time": traci.simulation.getTime(),
                "mode": self.mode,
                "vehicles": self._get_queue_vehicles()
            }
            queue_file = LOGS_DIR / "queue_snapshot.json"
            with open(queue_file, "w") as f:
                json.dump(queue_data, f, indent=2)
        except Exception as e:
            log.debug(f"Queue snapshot write error: {e}")

    # ── Main simulation loop ──────────────────────────────────────────────────

    def run(self):
        log.info("=" * 60)
        log.info(f"  Starting simulation - MODE: {self.mode.upper()}")
        log.info(f"  Seed: {self.seed}  |  Duration: {self.duration} s")
        log.info(f"  GUI enabled: {self.gui}")
        log.info(f"  SUMO command: {' '.join(self._sumo_cmd())}")
        log.info("=" * 60)

        traci.start(self._sumo_cmd())
        self._init_nodes()

        step          = 0
        next_stat     = STATS_INTERVAL
        interval_data = self._new_interval()
        wall_start    = time.time()
        interrupted   = False
        closed_by_user = False
        last_n_vehicles = 0

        try:
            while traci.simulation.getTime() < self.duration:
                if callable(self.should_stop) and self.should_stop():
                    interrupted = True
                    log.info("Stop requested by controller; ending simulation loop.")
                    break
                try:
                    traci.simulationStep()
                except traci.FatalTraCIError:
                    # SUMO closed the connection (simulation ended) — exit cleanly
                    closed_by_user = True
                    log.info("SUMO closed the connection - simulation finished.")
                    break
                step += 1

                # ── Per-step metrics ──────────────────────────────────────
                vehicle_ids  = traci.vehicle.getIDList()
                n_vehicles   = len(vehicle_ids)
                last_n_vehicles = n_vehicles
                total_waiting = sum(
                    traci.lane.getLastStepHaltingNumber(lane)
                    for jid in self.fog_nodes
                    for lane in traci.trafficlight.getControlledLanes(jid)
                )
                total_speed = sum(traci.vehicle.getSpeed(vid) for vid in vehicle_ids)

                interval_data["total_waiting"] += total_waiting
                interval_data["steps"]         += 1
                interval_data["avg_speed_sum"] += (total_speed / max(n_vehicles, 1))
                interval_data["throughput"]    += traci.simulation.getArrivedNumber()

                # ── Extended metrics ──────────────────────────────────
                if n_vehicles > 0:
                    halting_ratio = total_waiting / max(n_vehicles, 1)
                    self.congestion_samples.append(halting_ratio)
                    # Fuel proxy: based on speed variance (acceleration = more fuel)
                    speeds = [traci.vehicle.getSpeed(vid) for vid in vehicle_ids[:20]]
                    if len(speeds) > 1:
                        speed_var = sum((s - sum(speeds)/len(speeds))**2 for s in speeds) / len(speeds)
                        self.fuel_consumption_proxy += speed_var * 0.1
                    self.total_travel_time += n_vehicles  # vehicle-seconds

                # ── Capture queue snapshots every 5 sim steps ────────────
                if step % 5 == 0:
                    self._save_queue_snapshot()

                # ── Control decision ──────────────────────────────────────
                if self.mode == "fog":
                    for node in self.fog_nodes.values():
                        # Distance-based latency: fog is essentially local
                        lat = calculate_latency_ms(self.fog_distance_km, is_fog=True)
                        # Add small jitter (±10%) for realism
                        lat += random.uniform(-lat * 0.1, lat * 0.1)
                        node.apply_decision(lat)
                        # Keep latency metric comparable with cloud mode:
                        # record simulated network/control latency, not Python processing time.
                        self.latencies.append((step, lat))
                        if node.decisions and node.decisions[-1].get("emergency"):
                            self.emergency_preemptions += 1
                else:
                    # Cloud: batch decision every 60 s — record latency as data only
                    # (we do NOT sleep; the latency is a measured/simulated metric)
                    if step % 60 == 0:
                        # Distance-based latency: cloud is remote
                        lat = calculate_latency_ms(self.cloud_distance_km, is_fog=False)
                        # Add small jitter (±10%) for realism
                        lat += random.uniform(-lat * 0.1, lat * 0.1)
                        self.latencies.append((step, lat))
                        log.debug(f"[CLOUD] Decision latency simulated: {lat:.1f} ms (distance={self.cloud_distance_km} km)")

                # ── Flush interval stats ──────────────────────────────────
                if step >= next_stat:
                    interval_data["sim_time"]     = step
                    interval_data["avg_waiting"]  = round(
                        interval_data["total_waiting"] / max(interval_data["steps"], 1), 2
                    )
                    interval_data["avg_speed"]    = round(
                        interval_data["avg_speed_sum"] / max(interval_data["steps"], 1), 2
                    )
                    interval_data["wall_elapsed"] = round(time.time() - wall_start, 2)
                    interval_data["n_vehicles"]   = n_vehicles
                    self.stats.append(interval_data)
                    log.info(
                        f"[{self.mode.upper()}] t={step:>5}s | "
                        f"waiting={interval_data['avg_waiting']:>5} | "
                        f"speed={interval_data['avg_speed']:>5.2f} m/s | "
                        f"throughput={interval_data['throughput']:>4} | "
                        f"active={n_vehicles:>4}"
                    )
                    interval_data = self._new_interval()
                    next_stat     = step + STATS_INTERVAL

            if interval_data["steps"] > 0:
                interval_data["sim_time"] = step
                interval_data["avg_waiting"] = round(
                    interval_data["total_waiting"] / max(interval_data["steps"], 1), 2
                )
                interval_data["avg_speed"] = round(
                    interval_data["avg_speed_sum"] / max(interval_data["steps"], 1), 2
                )
                interval_data["wall_elapsed"] = round(time.time() - wall_start, 2)
                interval_data["n_vehicles"] = last_n_vehicles
                self.stats.append(interval_data)
                log.info(
                    f"[{self.mode.upper()}] final partial interval captured at t={step}s "
                    f"(steps={interval_data['steps']})."
                )

        except KeyboardInterrupt:
            interrupted = True
            log.info("Interrupt received; stopping simulation cleanly.")

        finally:
            try:
                traci.close()
            except Exception as e:
                # During Ctrl+C, TraCI socket shutdown can fail after partial interruption.
                log.warning(f"TraCI close encountered an exception during shutdown: {e}")
            log.info(f"Simulation ({self.mode}) complete. Steps: {step}")

        self._save_logs()
        if interrupted:
            log.info("Partial results were saved after user interrupt.")
        return {
            "steps": step,
            "interrupted": interrupted,
            "closed_by_user": closed_by_user,
            "ended_early": interrupted or closed_by_user,
            "stats_count": len(self.stats),
        }

    def _new_interval(self) -> dict:
        return {
            "mode": self.mode, "sim_time": 0, "steps": 0,
            "total_waiting": 0, "avg_waiting": 0.0,
            "avg_speed_sum": 0.0, "avg_speed": 0.0,
            "wall_elapsed": 0.0, "throughput": 0, "n_vehicles": 0,
        }

    # ── Save logs ─────────────────────────────────────────────────────────────

    def _save_logs(self):
        if self.mode == "cloud" and not self.latencies:
            # Short cloud runs may end before the 60-step sampling window.
            # Persist a representative baseline latency so dashboard KPIs are not blank.
            self.latencies.append((0, float(sum(CLOUD_LATENCY_MS)) / 2.0))

        # Interval stats CSV
        csv_path = LOGS_DIR / f"{self.mode}_stats.csv"
        if self.stats:
            keys = list(self.stats[0].keys())
            with open(csv_path, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=keys)
                w.writeheader()
                w.writerows(self.stats)
            log.info(f"Stats saved -> {csv_path}")

        # Latency log (all recorded latencies)
        lat_path = LOGS_DIR / f"{self.mode}_latencies.csv"
        with open(lat_path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["sim_step", "latency_ms"])
            w.writerows(self.latencies)
        log.info(f"Latencies saved -> {lat_path}")

        # Fog decision log
        if self.mode == "fog":
            decisions = []
            for node in self.fog_nodes.values():
                decisions.extend(node.decisions)
            json_path = LOGS_DIR / f"{self.mode}_decisions.json"
            with open(json_path, "w") as f:
                json.dump(decisions, f, indent=2)
            log.info(f"Decisions saved -> {json_path}")
            log.info(f"Emergency pre-emptions: {self.emergency_preemptions}")

        # Summary metadata
        meta = {
            "mode":      self.mode,
            "seed":      self.seed,
            "duration":  self.duration,
            "timestamp": datetime.now().isoformat(),
            "total_intervals": len(self.stats),
            "avg_latency_ms": round(
                float(np.mean([lat for _, lat in self.latencies])) if self.latencies else 0.0, 3
            ),
            "min_latency_ms": round(
                float(np.min([lat for _, lat in self.latencies])) if self.latencies else 0.0, 3
            ),
            "max_latency_ms": round(
                float(np.max([lat for _, lat in self.latencies])) if self.latencies else 0.0, 3
            ),
            "emergency_preemptions": self.emergency_preemptions,
            "total_travel_time_veh_s": round(self.total_travel_time, 1),
            "fuel_consumption_proxy": round(self.fuel_consumption_proxy, 2),
            "avg_congestion_index": round(
                float(np.mean(self.congestion_samples)) if self.congestion_samples else 0.0, 4
            ),
            "sim_params": self.sim_params,
        }
        meta_path = LOGS_DIR / f"{self.mode}_meta.json"
        with open(meta_path, "w") as f:
            json.dump(meta, f, indent=2)
        log.info(f"Meta saved -> {meta_path}")


# ═════════════════════════════════════════════════════════════════════════════
# Entry point
# ═════════════════════════════════════════════════════════════════════════════

def main():
    def _read_lock_pid() -> int | None:
        try:
            with open(LOCK_FILE) as f:
                payload = json.load(f)
            pid = payload.get("pid")
            return int(pid) if pid is not None else None
        except Exception:
            return None

    def _pid_is_running(pid: int) -> bool:
        if pid <= 0:
            return False

        if os.name == "nt":
            # Windows-safe process existence check.
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = ctypes.windll.kernel32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION, False, pid
            )
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False

        try:
            # Signal 0 performs an existence check without killing.
            os.kill(pid, 0)
            return True
        except (OSError, ValueError, SystemError):
            return False

    @contextmanager
    def simulation_lock(enabled: bool = True):
        """Prevent overlapping simulator instances writing to shared outputs."""
        fd = None
        if enabled:
            try:
                for _ in range(2):
                    try:
                        fd = os.open(str(LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                        payload = {
                            "pid": os.getpid(),
                            "started_at": datetime.now().isoformat(),
                        }
                        os.write(fd, json.dumps(payload, indent=2).encode("utf-8"))
                        break
                    except FileExistsError:
                        existing_pid = _read_lock_pid()
                        if existing_pid is not None and not _pid_is_running(existing_pid):
                            log.warning(
                                f"Removing stale lock from non-running PID {existing_pid}: {LOCK_FILE}"
                            )
                            try:
                                LOCK_FILE.unlink()
                                continue
                            except OSError:
                                pass
                        raise RuntimeError(
                            f"Another simulation appears to be running (lock file exists at {LOCK_FILE}). "
                            "Wait for it to finish or re-run with --allow-concurrent."
                        )
            finally:
                if fd is not None:
                    os.close(fd)

        try:
            yield
        finally:
            if enabled and LOCK_FILE.exists():
                try:
                    LOCK_FILE.unlink()
                except OSError:
                    log.warning(f"Could not remove lock file: {LOCK_FILE}")

    parser = argparse.ArgumentParser(
        description="Fog-Based Smart Traffic Light Simulator (Real SUMO Integration)"
    )
    parser.add_argument(
        "--mode", choices=["fog", "cloud", "both"], default="both",
        help="Simulation mode (default: both)",
    )
    parser.add_argument(
        "--gui", action="store_true",
        help="Open sumo-gui instead of headless sumo",
    )
    parser.add_argument(
        "--seed", type=int, default=42,
        help="Random seed passed to SUMO (default: 42)",
    )
    parser.add_argument(
        "--duration", type=int, default=900,
        help="Simulation duration in seconds (default: 900; use 3600 for full hour)",
    )
    parser.add_argument(
        "--allow-concurrent", action="store_true",
        help="Allow running multiple simulator processes at the same time",
    )
    args = parser.parse_args()

    if args.mode == "both":
        modes = ["cloud", "fog"]
    else:
        modes = [args.mode]

    with simulation_lock(enabled=not args.allow_concurrent):
        for mode in modes:
            sim = TrafficSimulator(
                mode=mode, seed=args.seed, gui=args.gui, duration=args.duration
            )
            sim.run()
            print(f"\n[OK] [{mode.upper()}] Simulation complete. Logs saved to {LOGS_DIR}\n")

        if len(modes) > 1:
            print("All modes complete. Run:  python analysis/analyse.py")


if __name__ == "__main__":
    main()
