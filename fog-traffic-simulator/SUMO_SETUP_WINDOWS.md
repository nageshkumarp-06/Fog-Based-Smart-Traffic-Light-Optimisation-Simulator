# SUMO Installation Guide for Windows

## Problem
The `traci` module (SUMO Python API) is not found. This requires SUMO to be installed first.

## Solution: Install SUMO 1.26.0 on Windows

### Option 1: Download from Official SUMO Website (Recommended)

1. **Visit the download page:**
   - Go to: https://sumo.dlr.de/docs/Downloads.php
   - Look for the Windows section

2. **Download** (Choose ONE method):
   
   **Method A - MSI Installer (Easier):**
   - Download: `sumo-win64-1.26.0.msi`
   - File size: ~105 MB
   - Direct link: https://sourceforge.net/projects/sumo/files/sumo/v1.26.0/
   
   **Method B - Portable ZIP (No Installation):**
   - Download: `sumo-win64-1.26.0.zip`
   - File size: ~200 MB
   - Extract to: `C:\Program Files\sumo` or another location

3. **Install SUMO:**

   **If using MSI:**
   - Run the downloaded `.msi` file
   - Choose installation path: `C:\Program Files\sumo` (default)
   - Complete the installation

   **If using ZIP:**
   - Extract the zip file to `C:\Program Files\sumo`
   - (No installation wizard needed)

4. **Set Environment Variable `SUMO_HOME`:**

   **PowerShell (Admin):**
   ```powershell
   [System.Environment]::SetEnvironmentVariable("SUMO_HOME", "C:\Program Files\sumo", "User")
   ```

   **Or manually:**
   - Right-click "This PC" → Properties → Advanced system settings
   - Click "Environment Variables"
   - New User variable:
     - Name: `SUMO_HOME`
     - Value: `C:\Program Files\sumo`
   - Click OK and restart VS Code/terminal

5. **Verify Installation:**

   Open a new PowerShell terminal and run:
   ```powershell
   $env:SUMO_HOME
   sumo --version
   # Should output: sumo version X.X.X
   ```

### Option 2: Use OSGeo4W (Advanced - All-in-one)

1. Download OSGeo4W: https://trac.osgeo.org/osgeo4w/
2. Run the installer and select `sumo` package during setup
3. Set `SUMO_HOME` to the OSGeo4W installation path (usually `C:\OSGeo4W`)

---

## After Installing SUMO

### Update Python PATH
Once SUMO is installed, update your Python environment to include SUMO tools:

```powershell
# In PowerShell (from project directory):
cd "c:\Users\NAGESH KUMAR P\Documents\6th sem\cloud computing\fog-traffic-simulator\fog-traffic-simulator"

# Activate venv
..\.venv\Scripts\Activate.ps1

# Test import
python -c "import traci; print('✓ traci imported successfully')"
```

### Run the Simulation
```powershell
python fog_simulator.py --mode all --duration 300
```

---

## Troubleshooting

### "Module not found: traci"
- **Cause:** SUMO_HOME is not set or PATH is not updated
- **Fix:** 
  1. Verify `SUMO_HOME` env var is set: `echo $env:SUMO_HOME`
  2. Restart terminal/VS Code
  3. Ensure SUMO bin directory exists: `Test-Path "$env:SUMO_HOME\bin\sumo.exe"`

### Can't run SUMO command
- **Cause:** SUMO is not in PATH
- **Fix:** Add `C:\Program Files\sumo\bin` to Windows PATH environment variable

### MSI Installation Fails
- **Solution:** Use the portable ZIP version instead

### Permission Denied
- **Solution:** Run the terminal as Administrator

---

## Quick Verification Checklist

After installation, verify everything works:
```powershell
# 1. Check SUMO_HOME is set
$env:SUMO_HOME

# 2. SUMO executable exists
Test-Path "$env:SUMO_HOME\bin\sumo.exe"

# 3. SUMO runs
& "$env:SUMO_HOME\bin\sumo.exe" --version

# 4. Python can import traci
python -c "import traci; print('OK')"

# 5. Run test simulation
python fog_simulator.py --mode fog --duration 60
```

---

## Next Steps

Once SUMO is installed:
1. Run: `python build_network.py`
2. Run: `python fog_simulator.py --mode all --duration 300`
3. Open dashboard: http://127.0.0.1:5000

Enjoy your fog traffic simulator! 🚗
