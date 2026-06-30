#!/usr/bin/env python
"""
check_sumo_setup.py
===================
Verify SUMO installation and help troubleshoot issues.

Usage:
    python check_sumo_setup.py
"""

import os
import sys
import subprocess
from pathlib import Path

def check_sumo_home():
    """Check if SUMO_HOME environment variable is set."""
    sumo_home = os.environ.get("SUMO_HOME")
    if sumo_home:
        print(f"✓ SUMO_HOME is set: {sumo_home}")
        return Path(sumo_home)
    else:
        print("✗ SUMO_HOME environment variable not set")
        return None

def check_sumo_executable(sumo_home):
    """Check if sumo.exe exists."""
    if not sumo_home:
        return False
    
    exe_path = sumo_home / "bin" / "sumo.exe"
    if exe_path.exists():
        print(f"✓ SUMO executable found: {exe_path}")
        return True
    else:
        print(f"✗ SUMO executable not found at: {exe_path}")
        
        # Check common alternative paths
        alt_paths = [
            Path("C:\\Program Files\\sumo\\bin\\sumo.exe"),
            Path("C:\\Program Files (x86)\\sumo\\bin\\sumo.exe"),
            Path("C:\\sumo\\bin\\sumo.exe"),
        ]
        
        print("\n  Checking alternative paths:")
        for alt_path in alt_paths:
            if alt_path.exists():
                print(f"  ✓ Found at: {alt_path}")
                print(f"    Set SUMO_HOME to: {alt_path.parent.parent}")
                return True
            else:
                print(f"  ✗ Not found: {alt_path}")
        
        return False

def test_sumo_version(sumo_home):
    """Test if SUMO runs and check its version."""
    if not sumo_home:
        print("\nCannot test SUMO version (SUMO_HOME not set)")
        return False
    
    sumo_exe = sumo_home / "bin" / "sumo.exe"
    if not sumo_exe.exists():
        print("\nCannot test SUMO version (executable not found)")
        return False
    
    try:
        result = subprocess.run(
            [str(sumo_exe), "--version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            version_line = result.stdout.strip().split('\n')[0]
            print(f"✓ SUMO version: {version_line}")
            return True
        else:
            print(f"✗ SUMO returned error: {result.stderr}")
            return False
    except subprocess.TimeoutExpired:
        print("✗ SUMO command timed out")
        return False
    except Exception as e:
        print(f"✗ Error running SUMO: {e}")
        return False

def check_traci_import():
    """Check if traci module can be imported."""
    sumo_home = os.environ.get("SUMO_HOME")
    if sumo_home:
        sumo_tools = os.path.join(sumo_home, "tools")
        if sumo_tools not in sys.path:
            sys.path.insert(0, sumo_tools)
    
    try:
        import traci
        print("✓ traci module can be imported")
        return True
    except ImportError:
        print("✗ traci module cannot be imported")
        print("  (This is OK if using mock TraCI - see next check)")
        return False

def check_mock_traci():
    """Check if mock traci_stub is available."""
    stub_path = Path(__file__).parent / "fog_simulator" / "traci_stub.py"
    # Try different path variations
    paths_to_try = [
        stub_path,
        Path(__file__).parent / "fog-traffic-simulator" / "traci_stub.py",
        Path.cwd() / "traci_stub.py",
        Path.cwd().parent / "traci_stub.py",
    ]
    
    for path in paths_to_try:
        if path.exists():
            print(f"✓ Mock TraCI stub found: {path}")
            return True
    
    print("✗ Mock TraCI stub not found")
    return False

def main():
    print("=" * 70)
    print("SUMO Installation Checker")
    print("=" * 70)
    print()
    
    # Check 1: SUMO_HOME
    print("1. Checking SUMO_HOME environment variable...")
    sumo_home = check_sumo_home()
    print()
    
    # Check 2: Executable
    print("2. Checking SUMO executable...")
    exe_exists = check_sumo_executable(sumo_home)
    print()
    
    # Check 3: Version
    print("3. Testing SUMO version...")
    if exe_exists:
        version_ok = test_sumo_version(sumo_home)
    else:
        print("Skipping version test (executable not found)")
        version_ok = False
    print()
    
    # Check 4: traci import
    print("4. Checking traci module import...")
    traci_ok = check_traci_import()
    print()
    
    # Check 5: Mock traci
    print("5. Checking mock TraCI stub...")
    mock_ok = check_mock_traci()
    print()
    
    # Summary
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)
    
    if traci_ok and version_ok:
        print("✓ Real SUMO is ready! You can use the full simulator.")
        print()
        print("Run: python fog_simulator.py --mode all --duration 300")
        return 0
    elif mock_ok:
        print("✓ Mock TraCI is available - simulations will run with synthetic data.")
        print("  For real SUMO, follow the installation guide in INSTALL_REAL_SUMO.md")
        print()
        print("Run: python fog_simulator.py --mode all --duration 300")
        return 0
    else:
        print("✗ Neither real SUMO nor mock TraCI is available!")
        print()
        print("To install real SUMO:")
        print("  1. Read: INSTALL_REAL_SUMO.md")
        print("  2. Download SUMO from: https://sumo.dlr.de/docs/Downloads.php")
        print("  3. Extract to: C:\\Program Files\\sumo")
        print("  4. Set SUMO_HOME environment variable")
        print("  5. Restart terminal")
        return 1

if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
