"""
traci_stub.py
=============
Mock TraCI module for testing when SUMO is not installed.
Simulates traffic data for demonstration purposes.

This allows fog_simulator.py to run with synthetic data instead of real SUMO simulation.
Supports dynamic grid sizes via configure().
"""

import random
import time
from datetime import datetime

# ─── Exception Classes ───────────────────────────────────────────────────────
class FatalTraCIError(Exception):
    """Raised when TraCI encounters a fatal error."""
    pass


class TraCIException(Exception):
    """Base TraCI exception."""
    pass


# ─── Dynamic network data ─────────────────────────────────────────────────────
_GRID_SIZE = 3  # default
_VEHICLE_COUNT = 200

def _generate_junctions(grid_size: int) -> list[str]:
    """Generate junction IDs for a grid of given size (interior nodes only)."""
    junctions = []
    for r in range(grid_size):
        for c in range(grid_size):
            jid = f"{chr(65 + c)}{r}"
            # Interior nodes are traffic light junctions
            if 0 < r < grid_size - 1 and 0 < c < grid_size - 1:
                junctions.append(jid)
    # For small grids, include all nodes as TL junctions
    if not junctions:
        for r in range(grid_size):
            for c in range(grid_size):
                junctions.append(f"{chr(65 + c)}{r}")
    return sorted(junctions)

def _generate_edges(grid_size: int) -> list[str]:
    """Generate edge IDs for a grid of given size."""
    edges = []
    for r in range(grid_size):
        for c in range(grid_size):
            node = f"{chr(65 + c)}{r}"
            if c + 1 < grid_size:
                right = f"{chr(65 + c + 1)}{r}"
                edges.append(f"{node}{right}")
                edges.append(f"{right}{node}")
            if r + 1 < grid_size:
                up = f"{chr(65 + c)}{r + 1}"
                edges.append(f"{node}{up}")
                edges.append(f"{up}{node}")
    return edges

# Initialize with defaults
JUNCTIONS = _generate_junctions(_GRID_SIZE)
EDGES = _generate_edges(_GRID_SIZE)
VEHICLE_TYPES = ["car", "truck", "emergency", "motorcycle", "bus"]
VEHICLE_IDS = [f"veh_{i}" for i in range(1, _VEHICLE_COUNT + 1)]

def configure(grid_size: int = 3, vehicle_count: int = 200):
    """Reconfigure the mock TraCI for a different grid size."""
    global JUNCTIONS, EDGES, VEHICLE_IDS, _GRID_SIZE, _VEHICLE_COUNT
    _GRID_SIZE = grid_size
    _VEHICLE_COUNT = vehicle_count
    JUNCTIONS = _generate_junctions(grid_size)
    EDGES = _generate_edges(grid_size)
    VEHICLE_IDS = [f"veh_{i}" for i in range(1, vehicle_count + 1)]
    print(f"[MOCK TRACI] Configured: {grid_size}×{grid_size} grid, {len(JUNCTIONS)} junctions, {len(EDGES)} edges, {vehicle_count} vehicles")

class FakeConnection:
    """Mock TraCI connection."""
    
    def __init__(self):
        self.vehicles_on_net = 0
        self.current_step = 0
        self.start_time = time.time()
        self.vehicle_counter = 0
        self.tl_phases = {junc: 0 for junc in JUNCTIONS}
        self.vehicle_speeds = {}  # cache speeds per step for consistency
        
    def getTrafficLights(self):
        """Return list of traffic light junctions."""
        return JUNCTIONS
    
    def getVehicleIDs(self):
        """Return random set of current vehicles."""
        # Simulate traffic flow: 50-150 vehicles
        count = random.randint(50, 150)
        return random.sample(VEHICLE_IDS, min(count, len(VEHICLE_IDS)))
    
    def getVehicleSpeed(self, veh_id):
        """Return simulated vehicle speed (0-15 m/s)."""
        return random.uniform(0, 15)
    
    def getVehiclePosition(self, veh_id):
        """Return simulated vehicle position (x, y)."""
        return (random.uniform(0, 1000), random.uniform(0, 1000))
    
    def getVehicleType(self, veh_id):
        """Return simulated vehicle type."""
        if "car" in veh_id:
            return "car"
        return random.choice(VEHICLE_TYPES)
    
    def getVehicleRouteID(self, veh_id):
        """Return simulated route."""
        return random.choice(EDGES)
    
    def Lane(self, edge_id):
        """Return lane getter object."""
        return FakeLaneGetter(edge_id)
    
    def Vehicle(self, veh_id):
        """Return vehicle getter object."""
        return FakeVehicleGetter(veh_id)
    
    def TrafficLight(self, tl_id):
        """Return traffic light control object."""
        return FakeTrafficLight(tl_id, self)
    
    def Simulation(self):
        """Return simulation getter object."""
        return FakeSimulation(self)
    
    def simulation(self):
        """Lowercase alias for Simulation."""
        return self.Simulation()
    
    def vehicle(self, veh_id):
        """Lowercase alias for Vehicle."""
        return self.Vehicle(veh_id)
    
    def lane(self, lane_id):
        """Lowercase alias for Lane."""
        return self.Lane(lane_id)
    
    def trafficlight(self, tl_id):
        """Lowercase alias for TrafficLight."""
        return self.TrafficLight(tl_id)
    
    def vehicleType(self, vtype):
        """Return vehicle type getter object."""
        return FakeVehicleType(vtype)


class FakeLaneGetter:
    def __init__(self, edge_id):
        self.edge_id = edge_id
    
    def getLastStepVehicleIDs(self):
        """Return vehicles on this lane."""
        return random.sample(VEHICLE_IDS, random.randint(2, 10))
    
    def getLastStepOccupancy(self):
        """Lane occupancy 0-100%."""
        return random.uniform(10, 80)


class FakeVehicleGetter:
    def __init__(self, veh_id):
        self.veh_id = veh_id
    
    def getSpeed(self):
        return random.uniform(0, 15)
    
    def getPosition(self):
        return (random.uniform(0, 1000), random.uniform(0, 1000))
    
    def getType(self):
        return random.choice(VEHICLE_TYPES)
    
    def getRouteID(self):
        return random.choice(EDGES)
    
    def getLaneID(self):
        edge = random.choice(EDGES)
        return f"{edge}_0"


class FakeTrafficLight:
    def __init__(self, tl_id, conn):
        self.tl_id = tl_id
        self.conn = conn
        self.phase = 0
        self.program = "default"
    
    def getPhase(self):
        return self.conn.tl_phases.get(self.tl_id, 0)
    
    def setPhase(self, phase):
        self.conn.tl_phases[self.tl_id] = phase
    
    def getPhaseName(self):
        phases = ["N-S Green", "N-S Yellow", "E-W Green", "E-W Yellow"]
        return phases[self.getPhase() % 4]
    
    def getControlledLanes(self):
        """Return lanes controlled by this TL."""
        return [f"edge_{i}_0" for i in range(4)]


class FakeSimulation:
    def __init__(self, conn):
        self.conn = conn
    
    def getTime(self):
        """Simulation time in seconds."""
        return self.conn.current_step
    
    def getCurrentTime(self):
        """Timestamp."""
        return datetime.now().isoformat()
    
    def getLoadedVehicleNumber(self):
        """Total vehicles that travelled."""
        return self.conn.vehicle_counter
    
    def getArrivedVehicleNumber(self):
        """Vehicles that completed journeys."""
        return random.randint(10, 100)


class FakeVehicleType:
    def __init__(self, vtype):
        self.vtype = vtype
    
    def getLength(self):
        return 5.0 if "truck" in self.vtype else 4.0
    
    def getMaxSpeed(self):
        return 15.0


# Global connection instance
_fake_conn = None

def start(sumo_cmd=None, **kwargs):
    """Initialize simulation (stub)."""
    global _fake_conn
    _fake_conn = FakeConnection()
    print("[MOCK TRACI] Simulation started (stub mode - no real SUMO)")


def close():
    """Close simulation."""
    global _fake_conn
    if _fake_conn:
        _fake_conn = None
    print("[MOCK TRACI] Simulation closed")


def isLoaded():
    """Check if simulation is running."""
    return _fake_conn is not None


def step(step_length=1.0):
    """Advance simulation by one step."""
    if _fake_conn:
        _fake_conn.current_step += 1
        # Simulate some randomness
        if random.random() > 0.95:  # 5% chance new vehicle
            _fake_conn.vehicle_counter += 1
        return _fake_conn.current_step
    return 0


def simulationStep(step_length=1.0):
    """Alias for step() - advance simulation."""
    return step(step_length)


def getConnection():
    """Get the active connection."""
    return _fake_conn


# Lazy connection wrapper - creates fake connection on first access
class LazyConnection:
    def start(self, sumo_cmd=None, **kwargs):
        return start(sumo_cmd, **kwargs)
    
    def close(self):
        return close()
    
    def isLoaded(self):
        return isLoaded()
    
    def step(self, step_length=1.0):
        return step(step_length)
    
    def __getattr__(self, name):
        global _fake_conn
        if _fake_conn is None:
            start()
        return getattr(_fake_conn, name)


# Make this module act like the real traci module
import sys
_this_module = sys.modules[__name__]

# Override instance methods
_this_module.start = start
_this_module.close = close
_this_module.isLoaded = isLoaded
_this_module.step = step
_this_module.simulationStep = simulationStep
_this_module.getConnection = getConnection

# Add exception classes
_this_module.FatalTraCIError = FatalTraCIError
_this_module.TraCIException = TraCIException

# ─── Phase and Logic Classes for Traffic Lights ──────────────────────────────
class Phase:
    """Represents a traffic light phase."""
    def __init__(self, duration, state):
        self.duration = duration
        self.state = state

class Logic:
    """Represents traffic light logic."""
    def __init__(self, programID, type=0, currentPhaseIndex=0, phases=None, syncMode=0, subID=0, **kwargs):
        self.programID = programID
        self.type = int(type) if isinstance(type, int) else 0
        self.currentPhaseIndex = currentPhaseIndex
        self.phases = phases or []
        self.syncMode = syncMode
        self.subID = subID


# Add domain objects (traffic lights, vehicles, edges, etc.)
class TrafficLightDomain:
    def getIDList(self):
        return JUNCTIONS
    
    def getPhase(self, tl_id):
        if _fake_conn:
            return _fake_conn.tl_phases.get(tl_id, 0)
        return 0
    
    def setPhase(self, tl_id, phase):
        if _fake_conn:
            _fake_conn.tl_phases[tl_id] = phase
    
    def setPhaseDuration(self, tl_id, duration):
        """Set phase duration (stub - does nothing)."""
        pass
    
    def getControlledLinks(self, tl_id):
        """Return dummy controlled links data."""
        return [
            [("A0A1_0", "A1B1_0", 0)],  # link
            [("B1A1_0", "A1A0_0", 0)],  # link
        ]
    
    def getControlledLanes(self, tl_id):
        """Return lanes controlled by this traffic light."""
        return [f"{edge}_0" for edge in EDGES[:4]]
    
    def getPhaseName(self, tl_id):
        """Return current phase name."""
        phase = self.getPhase(tl_id)
        phases = ["N-S Green", "N-S Yellow", "E-W Green", "E-W Yellow"]
        return phases[phase % 4]
    
    def getCompleteRedYellowGreenDefinition(self, tl_id):
        """Return traffic light phases definition."""
        return None
    
    def setCompleteRedYellowGreenDefinition(self, tl_id, definition):
        """Set traffic light phases (stub - does nothing)."""
        pass
    
    def setPhaseName(self, tl_id, name):
        """Set phase by name (stub)."""
        pass
    
    def setProgram(self, tl_id, program_id):
        """Set traffic light program (stub)."""
        pass
    
    def setProgramLogic(self, tl_id, logic):
        """Set program logic (stub)."""
        pass
    
    # Class methods for Phase and Logic
    Phase = Phase
    Logic = Logic

class VehicleDomain:
    def getIDList(self):
        if _fake_conn:
            return _fake_conn.getVehicleIDs()
        return []
    
    def getSpeed(self, veh_id):
        if _fake_conn:
            return _fake_conn.getVehicleSpeed(veh_id)
        return 0
    
    def getPosition(self, veh_id):
        if _fake_conn:
            return _fake_conn.getVehiclePosition(veh_id)
        return (0, 0)
    
    def getTypeID(self, veh_id):
        """Return vehicle type — deterministic based on vehicle ID."""
        if "emergency" in veh_id.lower():
            return "emergency"
        # Use hash of ID for deterministic type
        h = hash(veh_id) % 100
        if h < 55:
            return "car"
        elif h < 65:
            return "truck"
        elif h < 73:
            return "bus"
        elif h < 90:
            return "motorcycle"
        else:
            return "emergency"
    
    def getRoadID(self, veh_id):
        """Return road/edge ID of vehicle."""
        return random.choice(EDGES) if EDGES else "A0A1"

    def getLaneID(self, veh_id):
        """Return lane ID of vehicle."""
        edge = random.choice(EDGES) if EDGES else "A0A1"
        return f"{edge}_0"

    def getWaitingTime(self, veh_id):
        """Return waiting time for vehicle."""
        return random.uniform(0, 30)

    def getAccumulatedWaitingTime(self, veh_id):
        """Return accumulated waiting time."""
        return random.uniform(0, 120)
    
    def getRouteID(self, veh_id):
        """Return route ID."""
        return "route_0"

class EdgeDomain:
    def getIDList(self):
        return EDGES

class LaneDomain:
    def getIDList(self):
        return [f"{edge}_0" for edge in EDGES]
    
    def getLastStepVehicleIDs(self, lane_id):
        """Return vehicles on a lane."""
        return random.sample(VEHICLE_IDS, min(random.randint(0, 5), len(VEHICLE_IDS)))
    
    def getLastStepHaltingNumber(self, lane_id):
        """Return number of halting (stopped) vehicles on lane."""
        return random.randint(0, 10)
    
    def getLastStepOccupancy(self, lane_id):
        """Lane occupancy 0-100%."""
        return random.uniform(10, 80)
    
    def getLength(self, lane_id):
        """Lane length in meters."""
        return 500.0
    
    def getMaxSpeed(self, lane_id):
        """Maximum speed on lane."""
        return 15.0

class SimulationDomain:
    def getTime(self):
        """Return current simulation time."""
        if _fake_conn:
            return _fake_conn.current_step
        return 0
    
    def getCurrentTime(self):
        """Return current timestamp."""
        return time.time()
    
    def getArrivedNumber(self):
        """Return number of vehicles that have arrived."""
        if _fake_conn:
            return max(0, _fake_conn.vehicle_counter - random.randint(5, 15))
        return 0
    
    def getDepartedNumber(self):
        """Return number of departed vehicles."""
        if _fake_conn:
            return _fake_conn.vehicle_counter
        return 0
    
    def getLoadedVehicleNumber(self):
        """Return total loaded vehicles."""
        if _fake_conn:
            return len(_fake_conn.getVehicleIDs())
        return 0
    
    def getCollidingVehiclesNumber(self):
        """Return number of colliding vehicles."""
        return 0
    
    def getEmergencyStoppingVehiclesNumber(self):
        """Return number of emergency stopping vehicles."""
        return 0

_this_module.trafficlight = TrafficLightDomain()
_this_module.vehicle = VehicleDomain()
_this_module.edge = EdgeDomain()
_this_module.lane = LaneDomain()
_this_module.simulation = SimulationDomain()

# Also add Phase and Logic classes at module level
_this_module.Phase = Phase
_this_module.Logic = Logic

print("[MOCK TRACI] Loaded - provides stub TraCI interface for SUMO simulation")
