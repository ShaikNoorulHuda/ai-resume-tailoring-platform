"""Zero-shot baseline: run the base Qwen2.5-1.5B-Instruct model (no LoRA
adapter) over the held-out test set and score it with evaluation/ats_eval.py.
Must be run BEFORE looking at the fine-tuned model's results, so the
baseline number isn't unconsciously anchored to what fine-tuning produced.

Usage:
    python baseline_eval.py --config config.yaml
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
    parser.add_argument("--test_path", type=str, default="../data/splits/test.jsonl")
    parser.add_argument("--output", type=str, default="../experiments/baseline_results.json")
    parser.add_argument("--max_examples", type=int, default=None, help="debug: cap eval set size")
    args = parser.parse_args()

    cfg = yaml.safe_load((THIS_DIR / args.config).read_text(encoding="utf-8"))

    import ats_eval  # noqa: E402  (needs evaluation/ on sys.path, done above)

    test_examples = load_jsonl(THIS_DIR / args.test_path)
    if args.max_examples:
        test_examples = test_examples[: args.max_examples]
    print(f"base_model={cfg['base_model']}, test examples={len(test_examples)}")

    model, tokenizer = load_model(cfg["base_model"], adapter_path=None, quantization=cfg["quantization"])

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
        "adapter": None,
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


if __name__ == "__main__":
    main()
