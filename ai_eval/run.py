"""Send the frozen requests to the providers in a config file and record every reply.

    python run.py --config providers.json --dry-run            # show what would be sent; no network, no key needed
    python run.py --config providers.json                      # real run (needs the API keys in environment variables)
    python run.py --config providers.selftest.json             # offline self-test of the harness with mock providers

Fairness: every provider gets the same frozen requests, the same system prompt, the same
temperature / output limit from the config, the same number of repeats; providers are
interleaved case by case (in a seeded random order) so time-of-day load affects them equally.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import platform
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import adapters  # noqa: E402

SECRET_KEYS = {"api_key", "key", "token", "secret"}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def load(config_path: Path):
    cfg = json.loads(config_path.read_text(encoding="utf8"))
    for p in cfg["providers"]:
        bad = [k for k in p if k.lower() in SECRET_KEYS]
        if bad:
            raise SystemExit(f"Provider '{p['name']}': do not put keys in the config file ({bad}). Use api_key_env.")
    cases = {c["id"]: c for c in json.loads((HERE / "dataset" / "cases.json").read_text(encoding="utf8"))["cases"]}
    frozen_path = HERE / "dataset" / "requests.frozen.jsonl"
    if not frozen_path.exists():
        raise SystemExit("dataset/requests.frozen.jsonl is missing — run `python freeze.py` first.")
    frozen = [json.loads(l) for l in frozen_path.read_text(encoding="utf8").splitlines() if l.strip()]
    return cfg, cases, frozen


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "providers.json"))
    ap.add_argument("--providers", help="comma-separated provider names (default: all in the config)")
    ap.add_argument("--repeats", type=int, help="override repeats per case")
    ap.add_argument("--limit", type=int, help="only the first N cases (smoke test)")
    ap.add_argument("--cases", help="comma-separated case ids")
    ap.add_argument("--dry-run", action="store_true", help="print the first rendered request per provider and exit")
    ap.add_argument("--out", help="output directory (default results/<timestamp>)")
    args = ap.parse_args(argv)

    cfg, cases, frozen = load(Path(args.config))
    provs = [p for p in cfg["providers"] if not args.providers or p["name"] in args.providers.split(",")]
    if args.cases:
        want = set(args.cases.split(","))
        frozen = [f for f in frozen if f["id"] in want]
    if args.limit:
        frozen = frozen[: args.limit]
    repeats = args.repeats or int(cfg.get("repeats", 1))

    ads = [adapters.make(p) for p in provs]
    if args.dry_run:
        for a in ads:
            r = a.render(frozen[0]["request"])
            body = json.dumps(r.get("body"), ensure_ascii=False)
            print(f"== {a.name} ({a.kind})\nURL: {r.get('url')}\nheaders: {r.get('headers')}\nbody (first 1500 chars): {body[:1500]}\n"
                  f"ready: {a.check_ready() or 'yes'}\n")
        print(f"{len(frozen)} cases × {repeats} repeat(s) × {len(ads)} provider(s) = {len(frozen) * repeats * len(ads)} calls")
        return

    problems = {a.name: a.check_ready() for a in ads}
    if any(problems.values()):
        for n, p in problems.items():
            if p:
                print(f"✗ {n}: {p}")
        raise SystemExit("Fix the configuration above (no calls were made).")

    run_id = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(args.out or HERE / "results" / run_id)
    out.mkdir(parents=True, exist_ok=True)
    meta = {
        "run_id": run_id, "started": dt.datetime.now().isoformat(timespec="seconds"),
        "cases_sha": sha(HERE / "dataset" / "cases.json"), "frozen_sha": sha(HERE / "dataset" / "requests.frozen.jsonl"),
        "prompt_sha": hashlib.sha256(adapters.system_prompt().encode()).hexdigest()[:16],
        "n_cases": len(frozen), "repeats": repeats, "python": platform.python_version(),
        "providers": [{k: v for k, v in p.items() if k != "api_key_env"} | {"api_key_env": p.get("api_key_env")} for p in provs],
        "simulated": all(a.kind.startswith("mock") for a in ads),
    }
    rnd = random.Random(cfg.get("seed", 7))
    files = {a.name: open(out / f"{a.name}.jsonl", "w", encoding="utf8") for a in ads}
    conc = int(cfg.get("concurrency", 1))

    def job(a, f, rep):
        reply = a.call(f["request"], cases[f["id"]], f)
        return a.name, {"id": f["id"], "repeat": rep, "category": f["category"], **asdict(reply)}

    total = len(frozen) * repeats * len(ads)
    done = 0
    with ThreadPoolExecutor(max_workers=conc * len(ads)) as pool:
        for rep in range(1, repeats + 1):
            for f in frozen:
                order = ads[:]
                rnd.shuffle(order)
                futs = [pool.submit(job, a, f, rep) for a in order]
                for fu in futs:
                    name, row = fu.result()
                    files[name].write(json.dumps(row, ensure_ascii=False) + "\n")
                    files[name].flush()
                    done += 1
                    status = "ok" if row["ok"] and row["parsed"] is not None else (row["error"] or row["parse_error"])
                    print(f"[{done}/{total}] {name:>14} {row['id']} r{rep}: {status} {row['latency_ms'] or 0:.0f} ms", flush=True)
    for fh in files.values():
        fh.close()
    meta["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    (out / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf8")
    print(f"\nRaw replies saved in {out}\nNext: python score.py {out} --config {args.config}")


if __name__ == "__main__":
    main()
