# Upgrade to Real SUMO - Complete Installation Guide

Your fog-traffic-simulator is currently running with **mock TraCI** (synthetic data). This guide will help you upgrade to the **real SUMO** traffic simulator for authentic traffic simulation.

---

## Current Status

✅ **Mock TraCI Working** - Simulations run with synthetic data
- All 3 modes (cloud, fog, ml_fog) functional
- Output files generated successfully
- Dashboard-ready

🔄 **Real SUMO** - Manual installation required (network downloads not completing)

---

## Step 1: Download SUMO 1.26.0 (Windows 64-bit)

### Option A: Direct Download from Official Sources

Choose ONE of the following:

1. **SUMO Official Website:**
   - Go to: https://sumo.dlr.de/docs/Downloads.php
   - Scroll to "Windows" section
   - Download: `sumo-win64-1.26.0.msi` or `sumo-win64-1.26.0.zip`

2. **SourceForge Mirror:**
   - Go to: https://sourceforge.net/projects/sumo/files/sumo/v1.26.0/
   - Download: `sumo-win64-1.26.0.zip` (~200 MB)

3. **GitHub Releases:**
   - Go to: https://github.com/eclipse-sumo/sumo/releases
   - Look for: v1.26.0
   - Download: `sumo-win64-v1_26_0.zip`

---

## Step 2: Extract or Install SUMO

### If you downloaded the ZIP file:

1. Right-click the `.zip` file → "Extract All"
2. Extract to: `C:\Program Files\sumo`
   - Create the `sumo` folder if it doesn't exist
   - The folder structure should be: `C:\Program Files\sumo\bin\sumo.exe`

### If you downloaded the MSI installer:

1. Double-click the `.msi` file
2. Choose installation path: `C:\Program Files\sumo` (recommended)
3. Complete the installation wizard

**Verify the installation:**
```powershell
Test-Path "C:\Program Files\sumo\bin\sumo.exe"
# Should return: True
```

---

## Step 3: Set the SUMO_HOME Environment Variable

### Using PowerShell (Recommended):

Run this **once** in PowerShell:

```powershell
[System.Environment]::SetEnvironmentVariable("SUMO_HOME", "C:\Program Files\sumo", "User")
```

**Verify it was set:**
```powershell
$env:SUMO_HOME
# Should show: C:\Program Files\sumo
```

### Using GUI (Alternative):

1. Press `Windows Key + Pause` or right-click "This PC" → Properties
2. Click "Advanced system settings"
3. Click "Environment Variables"
4. Under "User variables", click "New"
5. Variable name: `SUMO_HOME`
6. Variable value: `C:\Program Files\sumo`
7. Click OK and close all windows

---

## Step 4: Restart and Verify Installation

**Close and reopen all PowerShell/CMD windows** to load the new environment variable.

Then verify:

```powershell
# Check SUMO_HOME is set
$env:SUMO_HOME

# Test SUMO executable
& "$env:SUMO_HOME\bin\sumo.exe" --version
# Should output: sumo version 1.26.0
```

---

## Step 5: Test the Simulator with Real SUMO

Once SUMO is installed, test your simulator:

```powershell
cd "c:\Users\NAGESH KUMAR P\Documents\6th sem\cloud computing\fog-traffic-simulator\fog-traffic-simulator"

# Run a quick test (60 seconds)
python fog_simulator.py --mode fog --duration 60

# Run all three modes
python fog_simulator.py --mode all --duration 300
```

**Expected output:**
```
2026-03-13 ... [INFO] Using real SUMO from SUMO_HOME
2026-03-13 ... [INFO] Discovered 7 TL junctions: ['A1', 'B0', 'B1', 'B2', 'C1', 'D1', 'D2']
2026-03-13 ... [INFO] [FOG] t=   60s | waiting=XX.X | speed= X.XX m/s | throughput=   X
```

---

## Troubleshooting

### "SUMO_HOME is not set"
- **Solution:** You need to restart your terminal/PowerShell after setting the environment variable
- Or use PowerShell command above to set it temporarily

### "sumo.exe not found"
- **Solution:** Verify the path:
  ```powershell
  Test-Path "C:\Program Files\sumo\bin\sumo.exe"
  ```
- If False, check your SUMO installation directory, it might be at:
  - `C:\Program Files (x86)\sumo\bin\sumo.exe`
  - `C:\sumo\bin\sumo.exe` (if you extracted to C:\ drive)

### "Cannot import traci module"
- **Solution:** The code automatically falls back to mock TraCI
- Make sure `SUMO_HOME` is set correctly before starting Python

### "sumo --version" command not found
- **Solution:** SUMO is not in PATH. Try full path:
  ```powershell
  & "$env:SUMO_HOME\bin\sumo.exe" --version
  ```

### Simulation runs but produces no vehicles
- **Solution:** Real SUMO needs traffic route files. Build the network first:
  ```powershell
  python build_network.py
  ```

---

## Optional: Add to System Path

To use `sumo` command globally, add SUMO to system PATH:

```powershell
$path = [System.Environment]::GetEnvironmentVariable("PATH", "User")
$newPath = "$path;C:\Program Files\sumo\bin"
[System.Environment]::SetEnvironmentVariable("PATH", $newPath, "User")
```

Then restart terminal and test:
```powershell
sumo --version
```

---

## Run the Full Simulation

Once SUMO is verified working:

```powershell
# Test all 3 modes (30 seconds each)
python fog_simulator.py --mode all --duration 30

# Full simulation (300 seconds each mode)
python fog_simulator.py --mode all --duration 300

# View analysis
python analysis/analyse.py

# Start dashboard
python serve_dashboard.py
# Open: http://127.0.0.1:5000
```

---

## Switching Between Mock and Real SUMO

Your code automatically detects which to use:

- **Real SUMO installed + SUMO_HOME set**: Uses real SUMO
- **Real SUMO not available**: Falls back to mock TraCI

No code changes needed! 🚀

---

## What Changes with Real SUMO?

✅ **More realistic traffic** - Actual vehicle dynamics
✅ **Real SUMO network simulation** - Uses your traffic.sumocfg
✅ **True TraCI API** - Full physics simulation
✅ **Better metrics** - Realistic latency, speed, congestion data
✅ **Reproducible results** - Seed-based deterministic simulation

---

## Need Help?

- **SUMO Documentation:** https://sumo.dlr.de/docs/
- **FAQ:** https://sumo.dlr.de/docs/FAQ.html
- **Downloads:** https://sumo.dlr.de/docs/Downloads.php

---

**Your current setup is fully functional with mock data. This upgrade is optional for more realistic simulations.**
