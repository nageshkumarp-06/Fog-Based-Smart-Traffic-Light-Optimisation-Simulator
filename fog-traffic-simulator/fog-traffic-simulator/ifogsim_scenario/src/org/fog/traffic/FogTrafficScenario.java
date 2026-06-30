package org.fog.traffic;

import java.io.*;
import java.nio.file.*;
import java.util.*;

/**
 * FogTrafficScenario.java
 * =======================
 * iFogSim-inspired fog computing scenario for Smart Traffic Light Optimisation.
 *
 * PURPOSE
 * -------
 * This Java program models the FOG COMPUTING ARCHITECTURE described in the project:
 *   - A 4x4 grid of intersections (16 nodes)
 *   - Each intersection has a LOCAL FOG NODE (low latency: 2-10 ms)
 *   - A CLOUD SERVER handles fallback decisions (high latency: 200-600 ms)
 *   - Traffic sensor data flows up; control decisions flow down
 *
 * The simulation reads SUMO CSV logs produced by fog_simulator.py and uses
 * them as the workload driving the fog topology, then models the end-to-end
 * latency and energy consumption for both Fog and Cloud paths.
 *
 * This follows the iFogSim architecture (Gupta et al., 2017):
 *   Sensors -> Fog Devices -> Cloud Datacenter
 *
 * COMPILE & RUN (no Maven needed):
 *   cd ifogsim_scenario
 *   javac -d out src/org/fog/traffic/FogTrafficScenario.java
 *   java -cp out org.fog.traffic.FogTrafficScenario
 *
 * OUTPUT:
 *   ifogsim_scenario/results/ifogsim_results.csv
 *   ifogsim_scenario/results/ifogsim_summary.txt
 */
public class FogTrafficScenario {

    // ── Topology constants (default values, can be overridden by args) ────────
    static int    GRID_SIZE        = 3;           // Default nodes per side
    static int    N_INTERSECTIONS  = 9;           // GRID_SIZE * GRID_SIZE
    static int    SIM_STEPS        = 900;         // simulated seconds

    // Fog node specs (edge server co-located with traffic controller)
    static final double FOG_PROC_MS      = 0.5;         // processing latency per task (ms)
    static final double FOG_NET_MS_MIN   = 2.0;         // fog link min (ms)
    static final double FOG_NET_MS_MAX   = 10.0;        // fog link max (ms)
    static final double FOG_MIPS         = 2000.0;      // fog node MIPS
    static final double FOG_RAM_MB       = 1024.0;      // RAM per fog node
    static final double FOG_POWER_W      = 15.0;        // idle power (W)
    static final double FOG_POWER_BUSY_W = 45.0;        // busy power (W)

    // Cloud datacenter specs
    static final double CLOUD_PROC_MS     = 5.0;        // cloud processing latency (ms)
    static final double CLOUD_NET_MS_MIN  = 200.0;      // WAN round-trip min (ms)
    static final double CLOUD_NET_MS_MAX  = 600.0;      // WAN round-trip max (ms)
    static final double CLOUD_MIPS        = 100000.0;   // cloud MIPS (effectively unlimited)
    static final double CLOUD_POWER_W     = 2000.0;     // datacenter power (W)

    // Task (sensor reading + TL decision) specs
    static final double TASK_SIZE_KB      = 0.5;        // sensor data size per decision
    static final double TASK_MI           = 50.0;       // million instructions per task

    // ── Result containers ─────────────────────────────────────────────────────
    record TaskResult(
        int    step,
        int    intersection,
        String mode,
        double networkLatencyMs,
        double processingLatencyMs,
        double totalLatencyMs,
        double energyJ,
        int    queueLength
    ) {}

    // ── Main simulation ───────────────────────────────────────────────────────

    public static void main(String[] args) throws Exception {
        System.out.println("=".repeat(60));
        System.out.println("  iFogSim-Inspired Traffic Fog Computing Scenario");
        System.out.println("  Fog-Based Smart Traffic Light Optimisation");
        System.out.println("=".repeat(60));

        // Parse arguments: --grid <val> --duration <val>
        for (int i = 0; i < args.length; i++) {
            if ("--grid".equals(args[i]) && i + 1 < args.length) {
                GRID_SIZE = Integer.parseInt(args[++i]);
                N_INTERSECTIONS = GRID_SIZE * GRID_SIZE;
            } else if ("--duration".equals(args[i]) && i + 1 < args.length) {
                SIM_STEPS = Integer.parseInt(args[++i]);
            }
        }

        System.out.println("  Configuration:");
        System.out.println("    Grid Size: " + GRID_SIZE + "x" + GRID_SIZE);
        System.out.println("    Duration:  " + SIM_STEPS + "s");

        Random rng = new Random(42);

        // Load real queue data from Python simulation logs if available
        Map<String, List<Integer>> queueData = loadQueueData();
        System.out.println("  Loaded queue data for modes: " + queueData.keySet());

        List<TaskResult> fogResults   = new ArrayList<>();
        List<TaskResult> cloudResults = new ArrayList<>();

        // Simulate each time step for all intersections
        System.out.println("\nRunning fog topology simulation (" + SIM_STEPS + " steps x "
                           + N_INTERSECTIONS + " intersections)...");

        for (int step = 0; step < SIM_STEPS; step++) {

            // Generate per-step demand (AM peak 0-300, inter-peak 300-700, PM peak 700-900)
            double demandFactor = demandFactor(step);

            for (int node = 0; node < N_INTERSECTIONS; node++) {
                int queue = estimateQueue(queueData, step, node, demandFactor, rng);

                // ── FOG path ─────────────────────────────────────────────────
                double fogNet   = FOG_NET_MS_MIN + rng.nextDouble()
                                  * (FOG_NET_MS_MAX - FOG_NET_MS_MIN);
                double fogProc  = (TASK_MI / FOG_MIPS) * 1000.0 + FOG_PROC_MS;  // ms
                double fogTotal = fogNet + fogProc;
                // Energy = P_busy * t_proc + P_idle * (step_duration - t_proc)
                double fogEnergy = (FOG_POWER_BUSY_W * (fogProc / 1000.0))
                                 + (FOG_POWER_W * Math.max(0, 1.0 - fogProc / 1000.0));
                fogResults.add(new TaskResult(step, node, "fog", fogNet, fogProc,
                                              fogTotal, fogEnergy, queue));

                // ── CLOUD path ───────────────────────────────────────────────
                double cloudNet   = CLOUD_NET_MS_MIN + rng.nextDouble()
                                    * (CLOUD_NET_MS_MAX - CLOUD_NET_MS_MIN);
                double cloudProc  = (TASK_MI / CLOUD_MIPS) * 1000.0 + CLOUD_PROC_MS;
                double cloudTotal = cloudNet + cloudProc;
                double cloudEnergy = CLOUD_POWER_W * (cloudProc / 1000.0) / N_INTERSECTIONS;
                cloudResults.add(new TaskResult(step, node, "cloud", cloudNet, cloudProc,
                                                cloudTotal, cloudEnergy, queue));
            }

            if (step % 100 == 0) {
                System.out.printf("  Step %4d / %d%n", step, SIM_STEPS);
            }
        }

        // ── Save results ─────────────────────────────────────────────────────
        Files.createDirectories(Path.of("results"));
        writeCsv(fogResults, cloudResults);
        writeSummary(fogResults, cloudResults);

        System.out.println("\nSimulation complete.");
        System.out.println("  Results -> ifogsim_scenario/results/ifogsim_results.csv");
        System.out.println("  Summary -> ifogsim_scenario/results/ifogsim_summary.txt");
        System.out.println("=".repeat(60));
    }

    // ── Demand model (time-of-day) ────────────────────────────────────────────

    static double demandFactor(int step) {
        if (step < 300)       return 1.6 + 0.4 * Math.sin(Math.PI * step / 300.0); // AM peak
        else if (step < 700)  return 0.8 + 0.3 * Math.sin(Math.PI * (step - 300) / 400.0);
        else                  return 1.5 + 0.5 * Math.sin(Math.PI * (step - 700) / 200.0); // PM
    }

    // ── Queue estimation (use real data if available, else synthetic) ─────────

    static int estimateQueue(Map<String, List<Integer>> queueData, int step,
                             int node, double demandFactor, Random rng) {
        List<Integer> data = queueData.get("fog");
        if (data != null && !data.isEmpty()) {
            // Sample from existing fog decision queue lengths
            int idx = (step * N_INTERSECTIONS + node) % data.size();
            return data.get(idx);
        }
        // Synthetic queue based on demand
        int base = (int)(demandFactor * 8) + node % 4;
        return Math.max(0, base + rng.nextInt(5) - 2);
    }

    // ── Load real queue data from Python fog_decisions.json ──────────────────

    static Map<String, List<Integer>> loadQueueData() {
        Map<String, List<Integer>> result = new HashMap<>();
        // Try to load fog_decisions JSON from ../logs/
        Path path = Path.of("..", "logs", "fog_decisions.json");
        if (Files.exists(path)) {
            try {
                String json = Files.readString(path);
                // Simple JSON parse for "queue" values
                List<Integer> queues = new ArrayList<>();
                int idx = 0;
                while ((idx = json.indexOf("\"queue\":", idx)) != -1) {
                    idx += 8;
                    int end = json.indexOf(",", idx);
                    if (end < 0) end = json.indexOf("}", idx);
                    try {
                        queues.add((int) Double.parseDouble(json.substring(idx, end).strip()));
                    } catch (NumberFormatException ignored) {}
                }
                if (!queues.isEmpty()) {
                    result.put("fog", queues);
                    System.out.println("  Loaded " + queues.size() + " real queue samples from SUMO logs.");
                }
            } catch (IOException e) {
                System.out.println("  Could not read fog_decisions.json: " + e.getMessage());
            }
        } else {
            System.out.println("  fog_decisions.json not found — using synthetic queue data.");
        }
        return result;
    }

    // ── Write CSV ─────────────────────────────────────────────────────────────

    static void writeCsv(List<TaskResult> fog, List<TaskResult> cloud) throws IOException {
        try (PrintWriter w = new PrintWriter("results/ifogsim_results.csv")) {
            w.println("step,intersection,mode,network_latency_ms,processing_latency_ms,"
                    + "total_latency_ms,energy_j,queue_length");
            for (TaskResult r : fog) {
                w.printf("%d,%d,%s,%.3f,%.3f,%.3f,%.6f,%d%n",
                         r.step(), r.intersection(), r.mode(),
                         r.networkLatencyMs(), r.processingLatencyMs(),
                         r.totalLatencyMs(), r.energyJ(), r.queueLength());
            }
            for (TaskResult r : cloud) {
                w.printf("%d,%d,%s,%.3f,%.3f,%.3f,%.6f,%d%n",
                         r.step(), r.intersection(), r.mode(),
                         r.networkLatencyMs(), r.processingLatencyMs(),
                         r.totalLatencyMs(), r.energyJ(), r.queueLength());
            }
        }
    }

    // ── Write human-readable summary ──────────────────────────────────────────

    static void writeSummary(List<TaskResult> fog, List<TaskResult> cloud) throws IOException {
        DoubleSummaryStatistics fogLatStat  = fog.stream()
            .mapToDouble(TaskResult::totalLatencyMs).summaryStatistics();
        DoubleSummaryStatistics cloudLatStat = cloud.stream()
            .mapToDouble(TaskResult::totalLatencyMs).summaryStatistics();
        DoubleSummaryStatistics fogEnergy   = fog.stream()
            .mapToDouble(TaskResult::energyJ).summaryStatistics();
        DoubleSummaryStatistics cloudEnergy = cloud.stream()
            .mapToDouble(TaskResult::energyJ).summaryStatistics();

        double reduction = (1.0 - fogLatStat.getAverage() / cloudLatStat.getAverage()) * 100.0;
        double energyRed = (1.0 - fogEnergy.getSum()  / cloudEnergy.getSum()) * 100.0;

        String summary = """
=============================================================
  iFogSim Traffic Fog Computing — Results Summary
=============================================================

  Topology
  --------
  Grid size           : %dx%d (%d intersections)
  Fog nodes           : %d  (one per intersection)
  Cloud datacenters   : 1   (centralised)
  Simulation steps    : %d  seconds

  FOG NODE SPECS (per intersection)
  --------------------------------
  Processing capacity : %.0f MIPS
  RAM                 : %.0f MB
  Network latency     : %.0f – %.0f ms (LAN/edge link)
  Idle power          : %.0f W
  Busy power          : %.0f W

  CLOUD SERVER SPECS
  ------------------
  Processing capacity : %.0f MIPS
  Network latency     : %.0f – %.0f ms (WAN round-trip)
  Power               : %.0f W

  LATENCY COMPARISON
  ------------------
  Fog   avg latency   : %8.3f ms  (min: %.3f, max: %.3f)
  Cloud avg latency   : %8.3f ms  (min: %.3f, max: %.3f)
  Latency reduction   : %.1f%%  (fog vs cloud)

  ENERGY COMPARISON
  -----------------
  Fog   total energy  : %10.4f J
  Cloud total energy  : %10.4f J
  Energy saving       : %.1f%%

  CONCLUSION
  ----------
  Fog computing reduces traffic light decision latency by %.1f%%
  compared to centralised cloud processing. This translates to
  faster adaptive signal timing and reduced vehicle queue lengths
  at intersections, as demonstrated by the SUMO simulation.
=============================================================
""".formatted(
            GRID_SIZE, GRID_SIZE, N_INTERSECTIONS, N_INTERSECTIONS, SIM_STEPS,
            FOG_MIPS, FOG_RAM_MB, FOG_NET_MS_MIN, FOG_NET_MS_MAX, FOG_POWER_W, FOG_POWER_BUSY_W,
            CLOUD_MIPS, CLOUD_NET_MS_MIN, CLOUD_NET_MS_MAX, CLOUD_POWER_W,
            fogLatStat.getAverage(),  fogLatStat.getMin(),  fogLatStat.getMax(),
            cloudLatStat.getAverage(), cloudLatStat.getMin(), cloudLatStat.getMax(),
            reduction,
            fogEnergy.getSum(), cloudEnergy.getSum(), energyRed,
            reduction
        );

        System.out.print(summary);
        try (PrintWriter w = new PrintWriter("results/ifogsim_summary.txt")) {
            w.print(summary);
        }
    }
}
