"""
ml_model/train_fog_model.py
============================
Trains a RandomForestRegressor on historical fog node decisions to predict
optimal green-phase duration.

Features:
  - queue          : halting vehicles at the intersection
  - sim_time_mod   : sim_step % 3600  (surrogate for time-of-day demand)
  - junction_enc   : integer-encoded junction ID
  - prev_duration  : previous green phase duration (lag feature)

Target:
  - duration (seconds) : the optimal green phase to assign

Run:
    python ml_model/train_fog_model.py

Output:
    ml_model/fog_model.pkl   — trained RandomForestRegressor
    ml_model/scaler.pkl      — StandardScaler for feature normalisation
    ml_model/feature_names.json
"""

import json
import sys
from pathlib import Path
import numpy as np

BASE_DIR   = Path(__file__).parent.parent
LOGS_DIR   = BASE_DIR / "logs"
MODEL_DIR  = Path(__file__).parent
MODEL_DIR.mkdir(exist_ok=True)

DATA_PATH  = LOGS_DIR / "fog_decisions.json"

# ── scikit-learn imports ──────────────────────────────────────────────────────
from sklearn.ensemble import RandomForestRegressor, GradientBoostingRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error, r2_score
import joblib


def load_and_engineer(path: Path) -> tuple:
    """
    Load fog_decisions.json and engineer features.
    Returns X (numpy array) and y (numpy array of durations).
    """
    with open(path) as f:
        records = json.load(f)

    if not records:
        raise ValueError("fog_decisions.json is empty — run fog simulation first.")

    # Sort by junction + sim_step for lag feature
    records = sorted(records, key=lambda r: (r["junction"], r["sim_step"]))

    JUNCTIONS = sorted({r["junction"] for r in records})
    junc_map  = {j: i for i, j in enumerate(JUNCTIONS)}

    X_rows, y_rows = [], []
    prev_dur  = {j: 30.0 for j in JUNCTIONS}       # initialise lag features

    for r in records:
        jid  = r["junction"]
        q    = r["queue"]
        t    = r["sim_step"] % 3600
        jenc = junc_map[jid]
        prev_d = prev_dur[jid]
        dur  = float(r["duration"])

        # Feature engineering
        q_sqrt   = np.sqrt(max(q, 0))               # dampened queue signal
        t_sin    = np.sin(2 * np.pi * t / 3600)     # cyclic time encoding
        t_cos    = np.cos(2 * np.pi * t / 3600)

        X_rows.append([q, q_sqrt, t_sin, t_cos, jenc, prev_d])
        y_rows.append(dur)
        prev_dur[jid] = dur

    X = np.array(X_rows, dtype=np.float32)
    y = np.array(y_rows, dtype=np.float32)
    return X, y, JUNCTIONS


def train(X_tr, y_tr) -> RandomForestRegressor:
    model = RandomForestRegressor(
        n_estimators=200,
        max_depth=12,
        min_samples_leaf=5,
        random_state=42,
        n_jobs=-1,
    )
    model.fit(X_tr, y_tr)
    return model


def main():
    print(f"\n{'='*55}")
    print("  ML Fog Model Trainer")
    print(f"{'='*55}")

    if not DATA_PATH.exists():
        print(f"\nERROR: {DATA_PATH} not found.")
        print("Run:  python fog_simulator.py --mode fog   first.")
        sys.exit(1)

    print(f"\nLoading data: {DATA_PATH}")
    X, y, junctions = load_and_engineer(DATA_PATH)
    print(f"  Records  : {len(X)}")
    print(f"  Junctions: {junctions}")
    print(f"  Duration range: {y.min():.0f}–{y.max():.0f} s")

    # ── Scale features ────────────────────────────────────────────────────────
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    # ── Train / test split ────────────────────────────────────────────────────
    X_tr, X_te, y_tr, y_te = train_test_split(
        X_scaled, y, test_size=0.2, random_state=42
    )

    print(f"\nTraining RandomForest ({len(X_tr)} samples)...")
    model = train(X_tr, y_tr)

    # ── Evaluate ──────────────────────────────────────────────────────────────
    y_pred = model.predict(X_te)
    mae    = mean_absolute_error(y_te, y_pred)
    r2     = r2_score(y_te, y_pred)
    print(f"\nTest metrics:")
    print(f"  MAE : {mae:.3f} s")
    print(f"  R²  : {r2:.4f}")

    # ── Feature importances ───────────────────────────────────────────────────
    feat_names = ["queue", "queue_sqrt", "time_sin", "time_cos", "junction_enc", "prev_duration"]
    importances = dict(zip(feat_names, model.feature_importances_))
    print(f"\nFeature importances:")
    for fname, imp in sorted(importances.items(), key=lambda x: -x[1]):
        bar = "█" * int(imp * 40)
        print(f"  {fname:20s}: {imp:.4f}  {bar}")

    # ── Save model artefacts ──────────────────────────────────────────────────
    model_path   = MODEL_DIR / "fog_model.pkl"
    scaler_path  = MODEL_DIR / "scaler.pkl"
    feats_path   = MODEL_DIR / "feature_names.json"
    junc_path    = MODEL_DIR / "junctions.json"

    joblib.dump(model,  model_path)
    joblib.dump(scaler, scaler_path)
    with open(feats_path, "w") as f:
        json.dump(feat_names, f)
    with open(junc_path, "w") as f:
        json.dump(junctions, f)

    print(f"\nModel saved → {model_path}")
    print(f"Scaler saved → {scaler_path}")
    print(f"\nRun: python fog_simulator.py --mode ml_fog\n")


if __name__ == "__main__":
    main()
