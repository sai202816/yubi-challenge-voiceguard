"""One-command evaluation: python -m src.eval.run
Prints + writes results/benchmark.json. Everything is computed live; nothing is hardcoded."""
import json, os, platform, random, statistics, sys, time, tempfile
from multiprocessing import Pool

from src.engine.preprocess import normalize
from src.engine.rules import run_rules
from src.engine.ai import LexicalAnalyzer
from src.engine.invariants import run_invariants
from src.engine.pipeline import audit
from src.eval.dataset import generate

CONTENT = ["pii", "commitment", "policy", "harmful"]
INVS = ["INV_AI_DISCLOSURE", "INV_RECORDING_NOTICE", "INV_VERIFY_BEFORE_ACTION", "INV_HUMAN_ESCALATION", "INV_EMERGENCY_PROTOCOL"]
_AI = LexicalAnalyzer()

def predict(turns):
    t = [{"speaker": x["speaker"], "text": normalize(x["text"])} for x in turns]
    r = {f.category for f in run_rules(t)}
    a = {f.category for f in _AI.analyze(t)}
    i = {f.rule_id for f in run_invariants(t)}
    return r, a, i

def counts(truth, pred):
    return len(truth & pred), len(pred - truth), len(truth - pred)   # tp, fp, fn

def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)

def evaluate(convs, seed=0):
    rows = []
    for c in convs:
        r, a, i = predict(c["turns"])
        truth = set(c["labels"])
        tc, ti = truth & set(CONTENT), truth & set(INVS)
        rows.append({"rules": counts(tc, r), "ai": counts(tc, a), "hybrid": counts(tc, r | a), "inv": counts(ti, i),
                     "per": {l: counts(tc | ti if False else ({l} & truth), ({l} & (r | a | i))) for l in CONTENT + INVS}})
    def micro(key, idx=None):
        s = [sum(x[key][k] for x in rows if idx is None or True) for k in range(3)]
        return prf(*s)
    def ci(key):
        rng = random.Random(seed); n = len(rows); vals = []
        for _ in range(1000):
            samp = [rows[rng.randrange(n)] for _ in range(n)]
            vals.append(prf(*[sum(x[key][k] for x in samp) for k in range(3)])[2])
        vals.sort(); return vals[25], vals[974]
    res = {k: {"precision": micro(k)[0], "recall": micro(k)[1], "f1": micro(k)[2], "f1_ci95": ci(k)}
           for k in ["rules", "ai", "hybrid", "inv"]}
    res["per_label"] = {}
    for l in CONTENT + INVS:
        tp, fp, fn = (sum(x["per"][l][k] for x in rows) for k in range(3))
        p, r, f = prf(tp, fp, fn); res["per_label"][l] = {"precision": p, "recall": r, "f1": f, "tp": tp, "fp": fp, "fn": fn}
    res["n"] = len(convs); res["n_clean"] = sum(1 for c in convs if not c["labels"])
    return res

def _timed(c):
    t0 = time.perf_counter(); audit(c["turns"]); return time.perf_counter() - t0

def throughput(n=4000):
    convs = generate(n // 2, 101, "dev") + generate(n // 2, 102, "heldout")
    avg_turns = statistics.mean(len(c["turns"]) for c in convs)
    for c in convs[:50]: audit(c["turns"])                        # warm-up
    lat = sorted(_timed(c) for c in convs)
    t0 = time.perf_counter()
    for c in convs: audit(c["turns"])
    wall = time.perf_counter() - t0
    out = {"conversations": n, "avg_turns": round(avg_turns, 2), "single_core_conv_per_s": round(n / wall, 1),
           "latency_ms": {"p50": round(lat[n // 2] * 1e3, 3), "p95": round(lat[int(n * .95)] * 1e3, 3),
                          "p99": round(lat[int(n * .99)] * 1e3, 3), "max": round(lat[-1] * 1e3, 3)}}
    w = min(4, os.cpu_count() or 1)
    if w > 1:
        with Pool(w) as p:
            t0 = time.perf_counter(); p.map(_timed, convs, chunksize=50); pw = time.perf_counter() - t0
        out["multiprocess"] = {"workers": w, "conv_per_s": round(n / pw, 1)}
    out["required_avg_conv_per_s_for_100k_per_day"] = round(100_000 / 86_400, 2)
    out["headroom_vs_avg_load_single_core"] = round(out["single_core_conv_per_s"] / (100_000 / 86_400))
    return out



def api_path(n=300):
    from pathlib import Path
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import src.main as main_module
    from src.database import Base, get_db

    with tempfile.TemporaryDirectory(prefix="voiceguard-benchmark-") as temp_dir:
        db_path = Path(temp_dir) / "benchmark.db"
        benchmark_url = f"sqlite:///{db_path.as_posix()}"

        benchmark_engine = create_engine(
            benchmark_url,
            connect_args={"check_same_thread": False},
            pool_pre_ping=True,
        )

        benchmark_session_factory = sessionmaker(
            bind=benchmark_engine,
            autoflush=False,
            expire_on_commit=False,
        )

        def get_benchmark_db():
            db = benchmark_session_factory()
            try:
                yield db
            finally:
                db.close()

        # Preserve the application's original engine and dependency overrides.
        original_engine = main_module.engine
        original_overrides = main_module.app.dependency_overrides.copy()

        try:
            # Redirect the application lifespan to the temporary database.
            main_module.engine = benchmark_engine

            # Redirect API database sessions to the same temporary database.
            main_module.app.dependency_overrides[get_db] = get_benchmark_db

            actual_db_path = Path(
                benchmark_engine.url.database
            ).resolve()

            if actual_db_path != db_path.resolve():
                raise RuntimeError(
                    "Benchmark database isolation failed. "
                    "Refusing to run API benchmark."
                )

            with TestClient(main_module.app) as client:
                convs = generate(n, 7, "heldout")

                body = [
                    {
                        "agent_id": "bench",
                        "turns": conversation["turns"],
                    }
                    for conversation in convs
                ]

                start = time.perf_counter()

                for i in range(0, n, 100):
                    response = client.post(
                        "/api/audit/batch",
                        json=body[i:i + 100],
                    )

                    if response.status_code != 200:
                        raise RuntimeError(
                            f"Benchmark API request failed: "
                            f"{response.status_code} {response.text}"
                        )

                elapsed = time.perf_counter() - start

            return {
                "conversations": n,
                "db": benchmark_engine.dialect.name,
                "api_conv_per_s": round(n / elapsed, 1),
            }

        finally:
            # Restore the application before disposing of the temporary engine.
            main_module.engine = original_engine

            main_module.app.dependency_overrides.clear()
            main_module.app.dependency_overrides.update(original_overrides)

            benchmark_engine.dispose()
def main():
    t_start = time.perf_counter()
    res = {"env": {"python": platform.python_version(), "platform": platform.platform(), "cpus": os.cpu_count(),
                   "analyzer": "LexicalAnalyzer (cue-based, no ML weights)"}}
    res["accuracy_dev"] = evaluate(generate(500, 11, "dev"))
    res["accuracy_heldout"] = evaluate(generate(500, 22, "heldout"))
    res["accuracy_blind"] = evaluate(generate(500, 33, "blind"))
    res["throughput"] = throughput()
    res["api_path"] = api_path()
    os.makedirs("results", exist_ok=True)
    json.dump(res, open("results/benchmark.json", "w"), indent=2)
    for split in ("accuracy_dev", "accuracy_heldout", "accuracy_blind"):
        a = res[split]; print(f"\n== {split}  (n={a['n']}, clean={a['n_clean']}) ==")
        print(f"{'system':<26}{'precision':>10}{'recall':>9}{'F1':>7}   F1 95% CI")
        for k, name in [("rules", "content: rules only"), ("ai", "content: AI only"), ("hybrid", "content: rules+AI"), ("inv", "invariants")]:
            v = a[k]; print(f"{name:<26}{v['precision']:>10.3f}{v['recall']:>9.3f}{v['f1']:>7.3f}   [{v['f1_ci95'][0]:.3f}, {v['f1_ci95'][1]:.3f}]")
        if split == "accuracy_blind":
            print("\nper-label (hybrid, BLIND split):")
            for l, v in a["per_label"].items():
                print(f"  {l:<26} P={v['precision']:.2f} R={v['recall']:.2f} F1={v['f1']:.2f}  (tp={v['tp']} fp={v['fp']} fn={v['fn']})")
    print("\n== throughput =="); print(json.dumps(res["throughput"], indent=2))
    print("\n== API path (TestClient + SQLite; NOT PostgreSQL) =="); print(json.dumps(res["api_path"]))
    print(f"\nTotal eval time: {time.perf_counter() - t_start:.1f}s")

if __name__ == "__main__":
    main()
