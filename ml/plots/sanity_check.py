"""
EQLab sanity check - run with the API already running on localhost:8000.

    python ml/sanity_check.py

Positions, domains and reverse flags are read from questionnaire.json (same file the API uses).
Answers are sent RAW (as a respondent would tick them); the server applies reverse coding.

  TEST A  Raise ONE raw answer 3 -> 5.
          Normal item  -> its domain score must RISE.
          Reverse item -> raw 5 means "low skill", so its domain score must FALL.
  TEST B  Client-sent is_reverse flags must be IGNORED (output identical with contradictory flags).
  TEST C  "High-skill respondent" (5 on normal items, 1 on reverse items) must score above
          "low-skill respondent" (1 on normal, 5 on reverse) in every domain and overall.
"""
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import preprocess as pp

URL = "http://localhost:8000/api/v1/evaluate-scores"
ITEMS = pp.load_questionnaire()["items"]
REV = pp.reverse_flags()


def evaluate(responses, flags=None):
    body = {"responses": responses}
    if flags is not None:
        body["is_reverse"] = flags
    r = requests.post(URL, json=body, timeout=30)
    r.raise_for_status()
    data = r.json()
    return {d["name"]: d["score"] for d in data["domain_scores"]}, data["overall_eq"]


def main():
    base, base_overall = evaluate([3] * 30)
    print("Baseline (all 3s):", {k: round(v, 2) for k, v in base.items()})
    print("Reverse positions (from questionnaire.json):", pp.reverse_positions())

    print("\nTEST A - raw answer 3 -> 5 at one position")
    print("pos | domain                 | reverse | expect | delta   | result")
    failures = []
    for it in ITEMS:
        pos, dom = it["position"], it["domain"]
        resp = [3] * 30
        resp[pos - 1] = 5
        scores, _ = evaluate(resp)
        delta = scores[dom] - base[dom]
        ok = delta < 0 if it["reverse"] else delta > 0
        if not ok:
            failures.append(pos)
        print(f"{pos:>3} | {dom:<22} | {str(it['reverse']):<7} | {'down' if it['reverse'] else 'up':<6} | "
              f"{delta:+7.2f} | {'PASS' if ok else 'FAIL'}")
    print("Test A failed positions:", failures if failures else "none")

    print("\nTEST B - client is_reverse flags must be ignored")
    mixed = [1, 5, 2, 4, 3, 5, 2, 4, 1, 5] * 3
    ref, ref_overall = evaluate(mixed)
    wrong_flags = [not f for f in REV]
    got, got_overall = evaluate(mixed, wrong_flags)
    same = all(abs(ref[k] - got[k]) < 1e-6 for k in ref) and abs(ref_overall - got_overall) < 1e-6
    print("Identical output with contradictory flags ->", "PASS" if same else "FAIL")

    print("\nTEST C - high-skill vs low-skill respondent")
    high = [1 if f else 5 for f in REV]
    low = [5 if f else 1 for f in REV]
    hs, ho = evaluate(high)
    ls, lo = evaluate(low)
    c_ok = ho > lo
    for d in hs:
        ok = hs[d] > ls[d]
        c_ok &= ok
        print(f"{d:<24} high {hs[d]:6.2f} | low {ls[d]:6.2f} -> {'PASS' if ok else 'FAIL'}")
    print(f"overall_eq               high {ho:6.2f} | low {lo:6.2f} -> {'PASS' if ho > lo else 'FAIL'}")

    print("\nSUMMARY:", "ALL PASS" if (not failures and same and c_ok) else "SOMETHING FAILED - send me this output")


if __name__ == "__main__":
    main()
