#!/usr/bin/env python3
"""
Test script to demonstrate the distance-based latency model.
Shows how cloud vs fog latency varies based on distance parameters.
"""

# Replicate the calculation from fog_simulator.py
CLOUD_BASE_LATENCY_MS = 20.0
FOG_BASE_LATENCY_MS = 2.0
NETWORK_SPEED_PER_KM = 5.0

def calculate_latency_ms(distance_km: float, is_fog: bool = False) -> float:
    """Calculate latency based on distance."""
    base = FOG_BASE_LATENCY_MS if is_fog else CLOUD_BASE_LATENCY_MS
    network_delay = distance_km * NETWORK_SPEED_PER_KM
    return base + network_delay


print("=" * 70)
print("DISTANCE-BASED LATENCY MODEL DEMONSTRATION")
print("=" * 70)
print()
print("Latency Formula: latency_ms = base_latency + (distance_km * network_speed)")
print(f"  Cloud base latency: {CLOUD_BASE_LATENCY_MS} ms")
print(f"  Fog base latency: {FOG_BASE_LATENCY_MS} ms")
print(f"  Network speed: {NETWORK_SPEED_PER_KM} ms/km (fiber propagation)")
print()

# Test scenarios
scenarios = [
    ("Default (Cloud closer)", 12, 20),
    ("Cloud very close", 2, 20),
    ("Fog very close (ideal)", 12, 0.5),
    ("Both close", 5, 2),
    ("Cloud far away", 50, 1),
    ("Equal distance", 15, 15),
]

print("-" * 70)
print(f"{'Scenario':<25} {'Cloud Dist':<12} {'Fog Dist':<12} {'Cloud Latency':<15} {'Fog Latency':<15}")
print("-" * 70)

for scenario_name, cloud_dist, fog_dist in scenarios:
    cloud_lat = calculate_latency_ms(cloud_dist, is_fog=False)
    fog_lat = calculate_latency_ms(fog_dist, is_fog=True)
    
    print(f"{scenario_name:<25} {cloud_dist:<12.1f} {fog_dist:<12.1f} {cloud_lat:<15.1f} {fog_lat:<15.1f}")
    
    # Show comparison
    if cloud_lat < fog_lat:
        diff = fog_lat - cloud_lat
        pct = (diff / fog_lat) * 100
        print(f"  → Cloud is {diff:.1f} ms faster ({pct:.1f}% reduction)")
    elif fog_lat < cloud_lat:
        diff = cloud_lat - fog_lat
        pct = (diff / cloud_lat) * 100
        print(f"  → Fog is {diff:.1f} ms faster ({pct:.1f}% reduction)")
    else:
        print(f"  → Both have equal latency")
    print()

print("=" * 70)
print("KEY INSIGHTS:")
print("=" * 70)
print("• Fog computing reduces latency when fog distance < cloud distance")
print("• Lower fog distance (local edge computing) = better performance")
print("• Cloud distance affects WAN propagation delays")
print("• Real-world fog nodes are typically <1 km from sensors")
print("• Cloud datacenters are typically 10-100+ km away")
print()
