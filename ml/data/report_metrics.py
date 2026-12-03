"""
EQLab - metrics for the report (validation split of the SYNTHETIC dataset)

Put this file in your ml/ folder and run from the project root:
    python ml/report_metrics.py

It reloads the saved best model, rebuilds the SAME 80/20 split that train.py
used (seed 42) and prints numbers you can quote - always labelled as
"synthetic validation set". It also compares the network with simple scoring
(25 x (mean of corrected items - 1)) so you can answer "why a neural network?".
"""
import sys
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import random_split
from sklearn.metrics import (mean_absolute_error, r2_score, accuracy_score,
                             classification_report)

ML_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ML_DIR))

from train import EQAssessmentDataset   # same loader and safety checks as training
from model import EQLabMLP, ModelConfig
import preprocess as pp


def main():
    ckpt = torch.load(ML_DIR / "checkpoints" / "best_model.pth",
                      map_location="cpu", weights_only=False)
    model = EQLabMLP(ModelConfig(**ckpt["config"]))
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()

    ds = EQAssessmentDataset(str(ML_DIR / "data" / "oecd_synthetic_data.csv"),
                             str(ML_DIR / "data" / "metadata.json"))
    n_train = int(0.8 * len(ds))
    _, val = random_split(ds, [n_train, len(ds) - n_train],
                          generator=torch.Generator().manual_seed(42))
    idx = np.array(val.indices)

    X = ds.X[idx]
    with torch.no_grad():
        out = model(torch.tensor(X))
    facet_pred = out["facet_scores"].numpy()
    dom_pred = out["domain_scores"].numpy()
    overall_pred = out["overall_eq"].numpy().ravel()
    arch_pred = out["archetype_logits"].argmax(dim=1).numpy()

    facet_true = ds.y_facets[idx]
    dom_true = ds.y_domains[idx]
    overall_true = ds.y_overall_eq[idx]
    arch_true = ds.y_archetype[idx]

    domains = ds.metadata["domains"]
    archetypes = ds.metadata["archetypes"]

    # ---- simple (non-AI) scoring: 25 x (mean of corrected items - 1) per domain
    q2f = {int(k): v for k, v in pp.question_to_facet().items()}
    f2d = pp.facet_to_domain()
    base_dom = np.zeros_like(dom_true)
    for d_i, d in enumerate(domains):
        cols = [q for q in range(30) if f2d[q2f[q]] == d]
        base_dom[:, d_i] = 25.0 * (X[:, cols].mean(axis=1) - 1.0)
    base_overall = base_dom.mean(axis=1)

    print("=" * 70)
    print("EQLab metrics - SYNTHETIC validation set "
          f"({len(idx)} of {len(ds)} records)")
    print("=" * 70)
    print(f"Best checkpoint: epoch {ckpt['epoch']}")
    print("Stored at that epoch:", {k: round(float(v), 4)
                                    for k, v in ckpt["metrics"].items()})

    print("\n-- Network vs generator targets (points on the 0-100 scale)")
    print(f"Facet MAE   : {mean_absolute_error(facet_true, facet_pred):.2f}")
    print(f"Domain MAE  : {mean_absolute_error(dom_true, dom_pred):.2f}")
    print(f"Overall MAE : {mean_absolute_error(overall_true, overall_pred):.2f}")
    print(f"Domain R2   : {r2_score(dom_true, dom_pred):.3f}")
    for i, d in enumerate(domains):
        print(f"   {d:<24} MAE {mean_absolute_error(dom_true[:, i], dom_pred[:, i]):.2f}"
              f"  R2 {r2_score(dom_true[:, i], dom_pred[:, i]):.3f}")

    print("\n-- Simple scoring (no neural network) vs the same targets")
    print(f"Domain MAE  : {mean_absolute_error(dom_true, base_dom):.2f}")
    print(f"Overall MAE : {mean_absolute_error(overall_true, base_overall):.2f}")
    corr = [np.corrcoef(dom_pred[:, i], base_dom[:, i])[0, 1] for i in range(len(domains))]
    print(f"Correlation network vs simple scoring per domain: "
          f"{', '.join(f'{c:.3f}' for c in corr)}")

    print("\n-- Archetype (profile type) classification")
    acc = accuracy_score(arch_true, arch_pred)
    majority = np.bincount(ds.y_archetype).max() / len(ds)
    print(f"Accuracy         : {acc:.3f}")
    print(f"Always-guess-largest-class accuracy: {majority:.3f}")
    print(classification_report(arch_true, arch_pred, target_names=archetypes,
                                labels=list(range(len(archetypes))), zero_division=0))

    gap = np.abs(overall_pred - dom_pred.mean(axis=1))
    print("-- Reconciliation: |overall - mean of 5 domain scores|")
    print(f"mean gap {gap.mean():.2f}, largest gap {gap.max():.2f} points")

    print("\nQuote these ONLY as: 'on a held-out synthetic validation set'.")
    print("The same set chose the best checkpoint, so there is no separate test set.")


if __name__ == "__main__":
    main()
