"""Run every AI analysis once and print progress. Results are cached, so a re-run skips finished parts."""
import time
import traceback

from . import iso, shared, trade

STEPS = [("ISO readiness", iso.readiness), ("Contradictions", shared.conflicts),
         ("CUSMA origins + HS", trade.inputs), ("AMB-230 passport", trade.passport), ("File catalog", shared.catalog)]

if __name__ == "__main__":
    import sys
    want = [a.lower() for a in sys.argv[1:]]          # e.g. `python -m app.run_all contradictions catalog`
    t0 = time.time()
    for name, fn in STEPS:
        if want and not any(name.lower().startswith(w) for w in want):
            continue
        t = time.time()
        print(f"[{time.strftime('%H:%M:%S')}] {name}: started", flush=True)
        try:
            r = fn()
            size = {k: len(v) for k, v in r.items() if isinstance(v, list)}
            print(f"[{time.strftime('%H:%M:%S')}] {name}: done in {round(time.time() - t)} s {size}", flush=True)
        except Exception as e:
            print(f"[{time.strftime('%H:%M:%S')}] {name}: FAILED after {round(time.time() - t)} s: {e}", flush=True)
            traceback.print_exc()
    print(f"all finished in {round(time.time() - t0)} s", flush=True)
