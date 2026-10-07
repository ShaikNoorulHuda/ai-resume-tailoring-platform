"""Load the trained LoRA adapter, run it over the same held-out test set as
baseline_eval.py, and produce a baseline-vs-fine-tuned comparison table.
Requires baseline_eval.py to have already been run (refuses to fabricate a
comparison against a missing baseline).

Usage:
    python evaluate_model.py --config config.yaml --adapter ../experiments/lora_v1
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import yaml

THIS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(THIS_DIR))
sys.path.insert(0, str(THIS_DIR.parent / "evaluation"))

from generate import generate_resume, load_model  # noqa: E402


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=str, default="config.yaml")
    parser.add_argument("--adapter", type=str, default="../experiments/lora_v1")
    parser.add_argument("--test_path", type=str, default="../data/splits/test.jsonl")
    parser.add_argument("--baseline_results", type=str, default="../experiments/baseline_results.json")
    parser.add_argument("--output", type=str, default="../experiments/finetuned_results.json")
    parser.add_argument("--comparison_output", type=str, default="../experiments/comparison.json")
    parser.add_argument("--max_examples", type=int, default=None, help="debug: cap eval set size")
    args = parser.parse_args()

    cfg = yaml.safe_load((THIS_DIR / args.config).read_text(encoding="utf-8"))

    baseline_path = THIS_DIR / args.baseline_results
    if not baseline_path.exists():
        raise SystemExit(
            f"No baseline results at {baseline_path}. Run baseline_eval.py first -- "
            "a fine-tuned-only report with no baseline to compare against is not a valid evaluation."
        )
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))

    import ats_eval  # noqa: E402

    test_examples = load_jsonl(THIS_DIR / args.test_path)
    if args.max_examples:
        test_examples = test_examples[: args.max_examples]
    adapter_path = str((THIS_DIR / args.adapter).resolve())
    print(f"base_model={cfg['base_model']}, adapter={adapter_path}, test examples={len(test_examples)}")

    model, tokenizer = load_model(cfg["base_model"], adapter_path=adapter_path, quantization=cfg["quantization"])

    results = []
    start = time.time()
    for i, ex in enumerate(test_examples):
        generated = generate_resume(model, tokenizer, ex)
        report = ats_eval.evaluate(
            generated_resume=generated,
            master_resume=ex["master_resume"],
            job_description=ex["job_description"],
            supported_requirements=ex["supported_requirements"],
            unsupported_requirements=ex["unsupported_requirements"],
        )
        results.append({
            "index": i,
            "target_role": ex["target_role"],
            "generated_resume": generated,
            "report": report.to_dict(),
        })
        if (i + 1) % 10 == 0 or (i + 1) == len(test_examples):
            elapsed = time.time() - start
            print(f"[{i + 1}/{len(test_examples)}] ats_score={report.ats_score:.1f} elapsed={elapsed:.0f}s")

    scores = [r["report"]["ats_score"] for r in results]
    hallu_count = sum(1 for r in results if r["report"]["hallucination"]["hallucination_detected"])
    summary = {
        "model": cfg["base_model"],
        "adapter": adapter_path,
        "n_examples": len(results),
        "mean_ats_score": round(sum(scores) / len(scores), 2) if scores else 0.0,
        "min_ats_score": round(min(scores), 2) if scores else 0.0,
        "max_ats_score": round(max(scores), 2) if scores else 0.0,
        "n_hallucinated": hallu_count,
        "hallucination_rate": round(hallu_count / len(results), 4) if results else 0.0,
        "elapsed_seconds": round(time.time() - start, 1),
    }

    output_path = THIS_DIR / args.output
    output_path.write_text(json.dumps({"summary": summary, "results": results}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"saved to {output_path}")

    # Honest comparison -- report whichever direction the numbers actually go.
    b = baseline["summary"]
    comparison = {
        "baseline": b,
        "finetuned": summary,
        "delta_mean_ats_score": round(summary["mean_ats_score"] - b["mean_ats_score"], 2),
        "delta_hallucination_rate": round(summary["hallucination_rate"] - b["hallucination_rate"], 4),
        "finetuned_is_better": summary["mean_ats_score"] > b["mean_ats_score"],
    }
    comparison_path = THIS_DIR / args.comparison_output
    comparison_path.write_text(json.dumps(comparison, indent=2), encoding="utf-8")
    print("\n=== BASELINE vs FINE-TUNED ===")
    print(f"{'':20s} {'baseline':>12s} {'fine-tuned':>12s} {'delta':>10s}")
    print(f"{'mean_ats_score':20s} {b['mean_ats_score']:>12.2f} {summary['mean_ats_score']:>12.2f} {comparison['delta_mean_ats_score']:>10.2f}")
    print(f"{'hallucination_rate':20s} {b['hallucination_rate']:>12.4f} {summary['hallucination_rate']:>12.4f} {comparison['delta_hallucination_rate']:>10.4f}")
    print(f"saved comparison to {comparison_path}")


if __name__ == "__main__":
    main()
