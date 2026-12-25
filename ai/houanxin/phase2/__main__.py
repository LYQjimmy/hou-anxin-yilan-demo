import argparse
import json
from pathlib import Path
import re


def main():
    parser = argparse.ArgumentParser(description="HouAnxin private synthetic Phase 2; no network/deployment")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("generate", "train", "evaluate"):
        p = sub.add_parser(command)
        p.add_argument("--name", required=True)
        p.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
        if command == "generate":
            p.add_argument("--seed", type=int, default=20261107)
            p.add_argument("--sessions", type=int, default=300)
            p.add_argument("--ood-sessions", type=int, default=60)
            p.add_argument("--min-patients", type=int, default=20)
            p.add_argument("--max-patients", type=int, default=60)
            p.add_argument("--interval-seconds", type=int, default=180)
        elif command == "train":
            p.add_argument("--seed", type=int, default=20261107)
            p.add_argument("--threads", type=int, default=4)
            p.add_argument("--smoke", action="store_true")
    p = sub.add_parser("predict")
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "predict":
        from .learning import load_bundle, predict_bundle
        features = json.loads(args.input.read_text(encoding="utf-8"))
        bundle = load_bundle(args.model)
        print(json.dumps({"prediction_wait_minutes": float(predict_bundle(bundle, [features])[0]),
                          "model_version": bundle["model_version"], "data_origin": "synthetic"}, ensure_ascii=False))
        return
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", args.name):
        parser.error("Use a simple unique experiment name, not a path")
    if args.command == "generate":
        from .dataset import generate_dataset
        generate_dataset(args.root / "data" / "phase2" / args.name, master=args.seed, sessions=args.sessions,
                         ood_sessions=args.ood_sessions, min_patients=args.min_patients, max_patients=args.max_patients,
                         interval_seconds=args.interval_seconds, namespace=args.name)
    elif args.command == "train":
        if not 1 <= args.threads <= 8:
            parser.error("Use 1-8 CPU threads")
        from .experiment import train
        train(args.root, args.name, seed=args.seed, threads=args.threads, smoke=args.smoke)
    else:
        from .experiment import evaluate
        evaluate(args.root, args.name)


if __name__ == "__main__":
    main()
