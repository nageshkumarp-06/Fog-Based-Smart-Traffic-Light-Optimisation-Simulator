"""
build_network.py
================
Generates a SUMO grid network, routes, detectors, and config files.
Supports dynamic parameters for grid size, vehicle density, and vehicle types.

Usage (standalone):
    python build_network.py
    python build_network.py --grid-size 4 --density high --duration 1800

Usage (programmatic):
    from build_network import build_all
    build_all({"grid_size": 3, "vehicle_count": 800, "duration": 900, ...})
"""

import subprocess
import sys
import math
import os
import json
import argparse
import xml.etree.ElementTree as ET
from pathlib import Path

BASE_DIR   = Path(__file__).parent
CFG_DIR    = BASE_DIR / "sumo_config"
NET_FILE   = CFG_DIR / "traffic.net.xml"
DET_FILE   = CFG_DIR / "detectors.add.xml"
COMP_FILE  = CFG_DIR / "components.add.xml"
ROUTE_FILE = CFG_DIR / "traffic.rou.xml"
SUMOCFG    = CFG_DIR / "traffic.sumocfg"
DATA_DIR   = BASE_DIR / "logs"
SUMMARY_FILE = DATA_DIR / "network_components.json"

# ── Default parameters ────────────────────────────────────────────────────────
DEFAULTS = {
    "grid_size":      3,        # 3×3 nodes => 2×2 blocks
    "block_length":   220,      # meters per block
    "lanes_per_dir":  2,
    "speed_kmh":      50,       # km/h
    "vehicle_count":  600,      # total vehicles per hour across all flows
    "vehicle_types":  ["car", "truck", "bus", "motorcycle", "emergency"],
    "duration":       900,      # simulation seconds
    "detector_dist":  10,       # induction loop distance from stop-line
    "min_green":      15,
    "max_green":      60,
    "yellow":         3,
    "show_scene_objects": False,
}

# Vehicle type proportions (of total flow)
VEHICLE_PROPORTIONS = {
    "car":        0.55,
    "truck":      0.10,
    "bus":        0.08,
    "motorcycle": 0.17,
    "emergency":  0.02,
}

# Density presets (vehicles per hour multiplier)
DENSITY_PRESETS = {
    "low":    0.5,
    "medium": 1.0,
    "high":   1.8,
    "ultra":  2.5,
}

# Vehicle type XML attributes
VEHICLE_TYPE_ATTRS = {
    "car":        {"accel": "2.6", "decel": "4.5", "sigma": "0.5", "length": "5",
                   "minGap": "2.5", "maxSpeed": "50", "color": "1,0.8,0", "guiShape": "passenger"},
    "truck":      {"accel": "1.2", "decel": "3.5", "sigma": "0.3", "length": "14",
                   "minGap": "3.5", "maxSpeed": "30", "color": "0.6,0.4,0.2", "guiShape": "truck"},
    "bus":        {"accel": "1.2", "decel": "3.0", "sigma": "0.3", "length": "12",
                   "minGap": "3.0", "maxSpeed": "30", "color": "0.2,0.4,1", "guiShape": "bus"},
    "motorcycle": {"accel": "4.0", "decel": "6.0", "sigma": "0.7", "length": "2.5",
                   "minGap": "1.5", "maxSpeed": "60", "color": "0.9,0.2,0.9", "guiShape": "motorcycle"},
    "emergency":  {"accel": "4.0", "decel": "6.0", "sigma": "0.1", "length": "6",
                   "minGap": "2.0", "maxSpeed": "70", "color": "1,0,0", "guiShape": "emergency"},
}


# ═════════════════════════════════════════════════════════════════════════════
# Grid helpers
# ═════════════════════════════════════════════════════════════════════════════

def _node_id(row: int, col: int, grid_size: int) -> str:
    """Generate node ID from row/col. Matches netgenerate naming: A0, A1, B0, etc."""
    return f"{chr(65 + col)}{row}"


def _get_all_edges(grid_size: int) -> list[str]:
    """Get all non-internal edge IDs for a grid of given size."""
    edges = []
    for r in range(grid_size):
        for c in range(grid_size):
            node = _node_id(r, c, grid_size)
            # Right neighbor
            if c + 1 < grid_size:
                right = _node_id(r, c + 1, grid_size)
                edges.append(f"{node}{right}")
                edges.append(f"{right}{node}")
            # Up neighbor
            if r + 1 < grid_size:
                up = _node_id(r + 1, c, grid_size)
                edges.append(f"{node}{up}")
                edges.append(f"{up}{node}")
    return edges


def _get_routes_for_grid(grid_size: int) -> list[dict]:
    """Generate a set of routes (edge sequences) that traverse the grid."""
    routes = []
    
    # Horizontal routes (left-to-right and right-to-left) through each row
    for r in range(grid_size):
        # Left to right
        edges_lr = []
        for c in range(grid_size - 1):
            edges_lr.append(f"{_node_id(r, c, grid_size)}{_node_id(r, c + 1, grid_size)}")
        if len(edges_lr) >= 1:
            routes.append({"id": f"r_LR_row{r}", "edges": " ".join(edges_lr)})
        
        # Right to left
        edges_rl = []
        for c in range(grid_size - 1, 0, -1):
            edges_rl.append(f"{_node_id(r, c, grid_size)}{_node_id(r, c - 1, grid_size)}")
        if len(edges_rl) >= 1:
            routes.append({"id": f"r_RL_row{r}", "edges": " ".join(edges_rl)})
    
    # Vertical routes (bottom-to-top and top-to-bottom) through each column
    for c in range(grid_size):
        # Bottom to top
        edges_bt = []
        for r in range(grid_size - 1):
            edges_bt.append(f"{_node_id(r, c, grid_size)}{_node_id(r + 1, c, grid_size)}")
        if len(edges_bt) >= 1:
            routes.append({"id": f"r_BT_col{c}", "edges": " ".join(edges_bt)})
        
        # Top to bottom
        edges_tb = []
        for r in range(grid_size - 1, 0, -1):
            edges_tb.append(f"{_node_id(r, c, grid_size)}{_node_id(r - 1, c, grid_size)}")
        if len(edges_tb) >= 1:
            routes.append({"id": f"r_TB_col{c}", "edges": " ".join(edges_tb)})
    
    # Diagonal routes (if grid is large enough)
    if grid_size >= 3:
        # NE diagonal
        edges_ne = []
        for i in range(grid_size - 1):
            if i + 1 < grid_size:
                edges_ne.append(f"{_node_id(i, i, grid_size)}{_node_id(i, i + 1, grid_size)}")
                if i + 1 < grid_size - 1:
                    edges_ne.append(f"{_node_id(i, i + 1, grid_size)}{_node_id(i + 1, i + 1, grid_size)}")
        if len(edges_ne) >= 2:
            routes.append({"id": "r_diag_NE", "edges": " ".join(edges_ne)})
        
        # SW diagonal (reverse each edge)
        edges_sw = [f"{e[2:]}{e[:2]}" for e in reversed(edges_ne)]
        if len(edges_sw) >= 2:
            routes.append({"id": "r_diag_SW", "edges": " ".join(edges_sw)})
    
    # Short loop routes through center
    mid = grid_size // 2
    if mid > 0 and mid < grid_size - 1:
        n1 = _node_id(mid - 1, mid - 1, grid_size)
        n2 = _node_id(mid - 1, mid, grid_size)
        n3 = _node_id(mid, mid, grid_size)
        n4 = _node_id(mid, mid - 1, grid_size)
        routes.append({"id": "r_loop_cw", "edges": f"{n1}{n2} {n2}{n3} {n3}{n4} {n4}{n1}"})
        routes.append({"id": "r_loop_ccw", "edges": f"{n1}{n4} {n4}{n3} {n3}{n2} {n2}{n1}"})
    
    return routes


# ═════════════════════════════════════════════════════════════════════════════
# Network generation
# ═════════════════════════════════════════════════════════════════════════════

def run_netgenerate(grid_size=3, block_length=300, lanes_per_dir=2, speed_kmh=50) -> list[str]:
    """Call netgenerate and return the list of TL junction IDs."""
    speed_ms = round(speed_kmh / 3.6, 2)
    
    sumo_home = os.environ.get("SUMO_HOME")
    if sumo_home:
        ext = ".exe" if sys.platform.startswith("win") else ""
        netgenerate_exe = os.path.join(sumo_home, "bin", f"netgenerate{ext}")
    else:
        netgenerate_exe = "netgenerate.exe" if sys.platform.startswith("win") else "netgenerate"

    cmd = [
        netgenerate_exe,
        "--grid",
        f"--grid.number={grid_size}",
        f"--grid.length={block_length}",
        f"--default.lanenumber={lanes_per_dir}",
        f"--default.speed={speed_ms}",
        "--tls.guess=true",
        "--tls.guess.threshold=0",
        "--no-warnings",
        f"--output-file={NET_FILE}",
    ]

    print("[RUN] Running netgenerate...")
    print("  " + " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[WARN] netgenerate failed (returncode={result.returncode})")
        print("  stderr:", result.stderr[:2000] if result.stderr else "(none)")
        print("  Using existing network file if available...")
        if not NET_FILE.exists():
            print("  ERROR: No network file exists. Cannot proceed.")
            sys.exit(1)
    else:
        print(f"[OK] Network written -> {NET_FILE}")

    junctions = _get_tl_junctions()
    print(f"   TL junctions ({len(junctions)}): {junctions}")
    return junctions


def _get_tl_junctions() -> list[str]:
    """Return list of junction IDs that have traffic lights in the generated net."""
    tree = ET.parse(NET_FILE)
    root = tree.getroot()
    ids = []
    for junc in root.findall("junction"):
        if junc.attrib.get("type") == "traffic_light":
            ids.append(junc.attrib["id"])
    return sorted(ids)


def _get_controlled_lanes(net_root: ET.Element, junc_id: str) -> list[str]:
    """Return the incLanes (approach lanes) for a given junction."""
    for junc in net_root.findall("junction"):
        if junc.attrib.get("id") == junc_id:
            raw = junc.attrib.get("incLanes", "")
            return raw.split() if raw.strip() else []
    return []


def _get_lane_length(net_root: ET.Element, lane_id: str) -> float:
    """Look up the length of a lane in the network."""
    for edge in net_root.findall("edge"):
        if edge.attrib.get("function") == "internal":
            continue
        for lane in edge.findall("lane"):
            if lane.attrib.get("id") == lane_id:
                return float(lane.attrib.get("length", 100.0))
    return 100.0


# ═════════════════════════════════════════════════════════════════════════════
# Detectors
# ═════════════════════════════════════════════════════════════════════════════

def write_detectors(junctions: list[str], detector_dist: int = 10):
    """Write an additional-file with E1 induction loops on every approach lane."""
    tree   = ET.parse(NET_FILE)
    root   = tree.getroot()
    add    = ET.Element("additional")

    DATA_DIR.mkdir(exist_ok=True)
    loop_count = 0

    for junc_id in junctions:
        lanes = _get_controlled_lanes(root, junc_id)
        for lane_id in lanes:
            if lane_id.startswith(":"):
                continue
            length   = _get_lane_length(root, lane_id)
            pos      = max(0.0, length - detector_dist)
            det_id   = f"det_{lane_id}"
            out_file = str(DATA_DIR / f"det_{lane_id}.xml").replace("\\", "/")

            ET.SubElement(add, "inductionLoop", {
                "id":       det_id,
                "lane":     lane_id,
                "pos":      str(round(pos, 2)),
                "freq":     "30",
                "file":     out_file,
                "friendlyPos": "true",
            })
            loop_count += 1

    _indent(add)
    ET.ElementTree(add).write(DET_FILE, encoding="unicode", xml_declaration=True)
    print(f"[OK] Detectors written -> {DET_FILE}  ({loop_count} induction loops)")


# ═════════════════════════════════════════════════════════════════════════════
# Route generation (dynamic)
# ═════════════════════════════════════════════════════════════════════════════

def generate_routes(grid_size: int = 3, vehicle_count: int = 600,
                    vehicle_types: list[str] = None, duration: int = 900,
                    scenario: str = "default"):
    """
    Dynamically generate traffic.rou.xml based on user parameters.
    
    Args:
        grid_size: Number of nodes per side (3 = 3×3 grid)
        vehicle_count: Total vehicles per hour across all flows
        vehicle_types: List of vehicle type names to include
        duration: Simulation duration in seconds
        scenario: Preset scenario ('default', 'peak_hour', 'emergency')
    """
    if vehicle_types is None:
        vehicle_types = DEFAULTS["vehicle_types"]
    
    # Adapt parameters based on scenario
    if scenario == "peak_hour":
        vehicle_count = int(vehicle_count * 1.5)
        print(f"  [PEAK_HOUR] vehicle_count boosted to {vehicle_count}")
    elif scenario == "emergency":
        if "emergency" not in vehicle_types:
            vehicle_types.append("emergency")
        print("  [EMERGENCY] prioritization for emergency responders enabled.")
    
    root = ET.Element("routes")
    root.set("xmlns:xsi", "http://www.w3.org/2001/XMLSchema-instance")
    root.set("xsi:noNamespaceSchemaLocation", "http://sumo.dlr.de/xsd/routes_file.xsd")
    
    # Write vehicle types
    root.append(ET.Comment(" Vehicle types "))
    for vtype in vehicle_types:
        if vtype in VEHICLE_TYPE_ATTRS:
            attrs = {"id": vtype}
            attrs.update(VEHICLE_TYPE_ATTRS[vtype])
            ET.SubElement(root, "vType", attrs)
    
    # Generate routes for this grid
    route_defs = _get_routes_for_grid(grid_size)
    root.append(ET.Comment(f" {grid_size}×{grid_size} grid routes "))
    for rd in route_defs:
        ET.SubElement(root, "route", {"id": rd["id"], "edges": rd["edges"]})
    
    if not route_defs:
        print("[WARN] No routes generated for this grid size")
        return
    
    # Compute per-type flow rates
    total_proportion = sum(VEHICLE_PROPORTIONS.get(vt, 0.05) for vt in vehicle_types)
    
    # Create time periods: AM peak, inter-peak, PM peak
    periods = []
    if duration <= 900:
        periods = [{"name": "main", "begin": 0, "end": duration, "multiplier": 1.0}]
    elif duration <= 1800:
        mid = duration // 2
        periods = [
            {"name": "am", "begin": 0, "end": mid, "multiplier": 1.2},
            {"name": "pm", "begin": mid, "end": duration, "multiplier": 1.0},
        ]
    else:
        third = duration // 3
        periods = [
            {"name": "am", "begin": 0, "end": third, "multiplier": 1.3},
            {"name": "ip", "begin": third, "end": 2 * third, "multiplier": 0.7},
            {"name": "pm", "begin": 2 * third, "end": duration, "multiplier": 1.2},
        ]
    
    # Distribute flows evenly across routes
    n_routes = len(route_defs)
    flow_id = 0
    
    for period in periods:
        period_name = f"{scenario}_{period['name']}" if scenario != "default" else period['name']
        root.append(ET.Comment(f" {period_name.upper()} period ({period['begin']}-{period['end']}s) "))
        for vtype in vehicle_types:
            # Emergency scenario boosts emergency vehicle proportion
            if scenario == "emergency" and vtype == "emergency":
                proportion = 0.20
            else:
                proportion = VEHICLE_PROPORTIONS.get(vtype, 0.05) / total_proportion
            
            type_vph = int(vehicle_count * proportion * period["multiplier"])
            if type_vph <= 0:
                continue
            
            # Assign flows to routes (distribute across all routes)
            routes_for_type = route_defs[flow_id % n_routes: ] + route_defs[: flow_id % n_routes]
            active_route_count = min(max(1, type_vph), n_routes)
            routes_used = routes_for_type[:active_route_count]

            base_per_route = type_vph // active_route_count
            extra = type_vph % active_route_count

            for idx, rd in enumerate(routes_used):
                per_route_vph = base_per_route + (1 if idx < extra else 0)
                if per_route_vph <= 0:
                    continue
                fid = f"{period['name']}_{vtype}_{flow_id}"
                ET.SubElement(root, "flow", {
                    "id":          fid,
                    "route":       rd["id"],
                    "type":        vtype,
                    "begin":       str(period["begin"]),
                    "end":         str(period["end"]),
                    "vehsPerHour": str(per_route_vph),
                    "departLane":  "best",
                    "departSpeed": "max",
                })
                flow_id += 1
    
    # Emergency boost only for larger traffic loads; skip for very low-count runs.
    if "emergency" in vehicle_types and len(periods) > 1 and vehicle_count >= 80:
        em_start = periods[0]["end"]
        em_end = periods[-1]["begin"] if len(periods) > 2 else periods[-1]["end"]
        if em_end > em_start:
            em_route = route_defs[0]
            ET.SubElement(root, "flow", {
                "id":          f"emergency_extra_{flow_id}",
                "route":       em_route["id"],
                "type":        "emergency",
                "begin":       str(em_start),
                "end":         str(em_end),
                "vehsPerHour": "10",
                "departLane":  "best",
                "departSpeed": "max",
            })
    
    _indent(root)
    ET.ElementTree(root).write(ROUTE_FILE, encoding="unicode", xml_declaration=True)
    
    flow_count = len(root.findall("flow"))
    print(f"[OK] Routes written -> {ROUTE_FILE}  ({len(route_defs)} routes, {flow_count} flows)")


# ═════════════════════════════════════════════════════════════════════════════
# SUMO config generation
# ═════════════════════════════════════════════════════════════════════════════

def generate_sumocfg(duration: int = 900, include_scene_objects: bool = False):
    """Write traffic.sumocfg with the given duration."""
    cfg = ET.Element("configuration")
    cfg.set("xmlns:xsi", "http://www.w3.org/2001/XMLSchema-instance")
    cfg.set("xsi:noNamespaceSchemaLocation", "http://sumo.dlr.de/xsd/sumoConfiguration.xsd")
    
    inp = ET.SubElement(cfg, "input")
    ET.SubElement(inp, "net-file", {"value": "traffic.net.xml"})
    ET.SubElement(inp, "route-files", {"value": "traffic.rou.xml"})
    additional_files = "detectors.add.xml"
    if include_scene_objects:
        additional_files += ",components.add.xml"
    ET.SubElement(inp, "additional-files", {"value": additional_files})
    
    time = ET.SubElement(cfg, "time")
    ET.SubElement(time, "begin", {"value": "0"})
    ET.SubElement(time, "end", {"value": str(duration)})
    ET.SubElement(time, "step-length", {"value": "1.0"})
    
    proc = ET.SubElement(cfg, "processing")
    ET.SubElement(proc, "time-to-teleport", {"value": "300"})
    ET.SubElement(proc, "collision.action", {"value": "warn"})
    ET.SubElement(proc, "ignore-route-errors", {"value": "true"})
    
    report = ET.SubElement(cfg, "report")
    ET.SubElement(report, "verbose", {"value": "false"})
    ET.SubElement(report, "no-step-log", {"value": "true"})
    ET.SubElement(report, "no-warnings", {"value": "false"})
    ET.SubElement(report, "duration-log.statistics", {"value": "true"})
    
    _indent(cfg)
    ET.ElementTree(cfg).write(SUMOCFG, encoding="unicode", xml_declaration=True)
    print(f"[OK] SUMO config written -> {SUMOCFG}  (duration={duration}s)")


# ═════════════════════════════════════════════════════════════════════════════
# Scene components (visual overlays for SUMO GUI)
# ═════════════════════════════════════════════════════════════════════════════

def write_scene_components(grid_size: int = 3, block_length: int = 300):
    """Write extra visual objects for SUMO GUI — adapts to any grid size."""
    add = ET.Element("additional")

    def circle_shape(cx: float, cy: float, r: float, n: int = 24) -> str:
        pts = []
        for idx in range(n):
            ang = 2.0 * math.pi * idx / n
            x = cx + r * math.cos(ang)
            y = cy + r * math.sin(ang)
            pts.append(f"{x:.1f},{y:.1f}")
        return " ".join(pts)

    # Center of the grid
    center = block_length * (grid_size - 1) / 2.0
    
    # Central hub
    ET.SubElement(add, "poly", {
        "id": "center_outer_ring", "type": "island",
        "color": "0.98,0.62,0.15", "fill": "1", "layer": "8",
        "shape": circle_shape(center, center, 86),
    })
    ET.SubElement(add, "poly", {
        "id": "center_inner_ring", "type": "island",
        "color": "0.99,0.96,0.88", "fill": "1", "layer": "8",
        "shape": circle_shape(center, center, 56),
    })
    ET.SubElement(add, "poi", {
        "id": "center_hub", "type": "hub",
        "x": str(center), "y": str(center),
        "color": "1,0,0", "layer": "9",
    })

    # Building blocks at corners
    margin = 80
    bsize = 90
    corners = [
        ("block_nw", margin, center + margin),
        ("block_ne", center + margin, center + margin),
        ("block_sw", margin, margin - bsize),
        ("block_se", center + margin, margin - bsize),
    ]
    colors = ["0.75,0.75,0.85", "0.75,0.85,0.75", "0.85,0.75,0.75", "0.85,0.85,0.7"]
    for (bid, bx, by), col in zip(corners, colors):
        ET.SubElement(add, "poly", {
            "id": bid, "type": "building",
            "color": col, "fill": "1", "layer": "6",
            "shape": f"{bx},{by} {bx+bsize},{by} {bx+bsize},{by+bsize} {bx},{by+bsize}",
        })

    _indent(add)
    ET.ElementTree(add).write(COMP_FILE, encoding="unicode", xml_declaration=True)
    print(f"[OK] Scene components written -> {COMP_FILE}")


# ═════════════════════════════════════════════════════════════════════════════
# Component summary
# ═════════════════════════════════════════════════════════════════════════════

def write_component_summary(junctions: list[str], params: dict = None):
    """Write a readable JSON summary of network components and vehicle types."""
    tree = ET.parse(NET_FILE)
    root = tree.getroot()

    junction_count = sum(1 for j in root.findall("junction") if j.attrib.get("type") != "internal")
    tl_count = len(junctions)
    edge_count = sum(1 for e in root.findall("edge") if e.attrib.get("function") != "internal")
    lane_count = sum(
        len(e.findall("lane"))
        for e in root.findall("edge")
        if e.attrib.get("function") != "internal"
    )

    det_count = 0
    if DET_FILE.exists():
        det_tree = ET.parse(DET_FILE)
        det_root = det_tree.getroot()
        det_count = len(det_root.findall("inductionLoop"))

    vehicle_types = []
    flow_count = 0
    if ROUTE_FILE.exists():
        route_tree = ET.parse(ROUTE_FILE)
        route_root = route_tree.getroot()
        for vt in route_root.findall("vType"):
            vehicle_types.append({
                "id": vt.attrib.get("id", "unknown"),
                "maxSpeed": vt.attrib.get("maxSpeed", ""),
                "length": vt.attrib.get("length", ""),
                "guiShape": vt.attrib.get("guiShape", ""),
            })
        flow_count = len(route_root.findall("flow"))

    grid_size = params.get("grid_size", 3) if params else 3
    summary = {
        "grid": f"{grid_size-1}x{grid_size-1} blocks ({grid_size}x{grid_size} nodes)",
        "junctions": junction_count,
        "traffic_light_junctions": tl_count,
        "edges": edge_count,
        "lanes": lane_count,
        "detectors": det_count,
        "flows": flow_count,
        "vehicle_types": vehicle_types,
        "sim_params": params or {},
    }

    DATA_DIR.mkdir(exist_ok=True)
    with open(SUMMARY_FILE, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(f"[OK] Component summary saved -> {SUMMARY_FILE}")
    print("   Vehicles:", [v["id"] for v in vehicle_types])


# ═════════════════════════════════════════════════════════════════════════════
# Utilities
# ═════════════════════════════════════════════════════════════════════════════

def _indent(elem: ET.Element, level: int = 0):
    """Pretty-print XML in-place."""
    pad = "\n" + "    " * level
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = pad + "    "
        if not elem.tail or not elem.tail.strip():
            elem.tail = pad
        for child in elem:
            _indent(child, level + 1)
        if not child.tail or not child.tail.strip():
            child.tail = pad
    else:
        if level and (not elem.tail or not elem.tail.strip()):
            elem.tail = pad


# ═════════════════════════════════════════════════════════════════════════════
# Master builder (programmatic API)
# ═════════════════════════════════════════════════════════════════════════════

def build_all(params: dict = None) -> dict:
    """
    Build all SUMO config files from parameters.
    
    Args:
        params: Dictionary with keys from DEFAULTS. Missing keys use defaults.
                Also supports 'scenario': 'peak_hour' | 'emergency' | 'default'.
    
    Returns:
        Dictionary with build results including junction list.
    """
    if params is None:
        params = {}
    
    # Merge with defaults
    p = {**DEFAULTS, **params}
    
    # Apply density preset only when vehicle count mode is not fixed by controller.
    if "density" in params and params.get("vehicle_count_mode") not in {"random_20_35", "fixed_35"}:
        density = params["density"].lower()
        if density in DENSITY_PRESETS:
            p["vehicle_count"] = int(p["vehicle_count"] * DENSITY_PRESETS[density])
    
    CFG_DIR.mkdir(exist_ok=True)
    DATA_DIR.mkdir(exist_ok=True)
    
    print(f"\n{'=' * 60}")
    print(f"  Building SUMO Configuration")
    print(f"  Grid: {p['grid_size']}x{p['grid_size']} | Vehicles/hr: {p['vehicle_count']}")
    print(f"  Duration: {p['duration']}s | Types: {p['vehicle_types']}")
    print(f"{'=' * 60}\n")
    
    # 1. Generate network
    junctions = run_netgenerate(
        grid_size=p["grid_size"],
        block_length=p["block_length"],
        lanes_per_dir=p["lanes_per_dir"],
        speed_kmh=p["speed_kmh"],
    )
    
    # 2. Generate detectors
    write_detectors(junctions, detector_dist=p["detector_dist"])
    
    # 3. Generate scene components only when explicitly enabled.
    include_scene_objects = bool(p.get("show_scene_objects", False))
    if include_scene_objects:
        write_scene_components(grid_size=p["grid_size"], block_length=p["block_length"])
    
    # 4. Generate routes
    generate_routes(
        grid_size=p["grid_size"],
        vehicle_count=p["vehicle_count"],
        vehicle_types=p["vehicle_types"],
        duration=p["duration"],
        scenario=params.get("scenario", "default"),
    )
    
    # 5. Generate SUMO config
    generate_sumocfg(duration=p["duration"], include_scene_objects=include_scene_objects)
    
    # 6. Save junction list for ML model
    junc_file = BASE_DIR / "ml_model" / "junctions.json"
    junc_file.parent.mkdir(exist_ok=True)
    with open(junc_file, "w") as f:
        json.dump(junctions, f, indent=2)
    print(f"[OK] Junction list saved -> {junc_file}")
    
    # 7. Component summary
    write_component_summary(junctions, params=p)
    
    # Save params for dashboard
    params_file = DATA_DIR / "sim_params.json"
    with open(params_file, "w") as f:
        json.dump(p, f, indent=2, default=str)
    print(f"[OK] Simulation params saved -> {params_file}")
    
    return {"junctions": junctions, "params": p}


# ═════════════════════════════════════════════════════════════════════════════
# CLI entry point
# ═════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="Build SUMO network and config files")
    parser.add_argument("--grid-size", type=int, default=DEFAULTS["grid_size"],
                        help=f"Grid nodes per side (default: {DEFAULTS['grid_size']})")
    parser.add_argument("--block-length", type=int, default=DEFAULTS["block_length"],
                        help=f"Block length in meters (default: {DEFAULTS['block_length']})")
    parser.add_argument("--lanes", type=int, default=DEFAULTS["lanes_per_dir"],
                        help=f"Lanes per direction (default: {DEFAULTS['lanes_per_dir']})")
    parser.add_argument("--speed", type=int, default=DEFAULTS["speed_kmh"],
                        help=f"Speed limit in km/h (default: {DEFAULTS['speed_kmh']})")
    parser.add_argument("--vehicles", type=int, default=DEFAULTS["vehicle_count"],
                        help=f"Vehicles per hour (default: {DEFAULTS['vehicle_count']})")
    parser.add_argument("--density", choices=list(DENSITY_PRESETS.keys()),
                        help="Traffic density preset")
    parser.add_argument("--duration", type=int, default=DEFAULTS["duration"],
                        help=f"Simulation duration in seconds (default: {DEFAULTS['duration']})")
    args = parser.parse_args()
    
    params = {
        "grid_size": args.grid_size,
        "block_length": args.block_length,
        "lanes_per_dir": args.lanes,
        "speed_kmh": args.speed,
        "vehicle_count": args.vehicles,
        "duration": args.duration,
    }
    if args.density:
        params["density"] = args.density
    
    build_all(params)
    print(f"\n{'-' * 40}")
    print("Next step:  python run_simulation.py")


if __name__ == "__main__":
    main()
