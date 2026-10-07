"""Offline batch resume tailoring CLI.

Loads the base model + LoRA adapter once, then runs generate_resume() +
ats_eval.evaluate() over every row of a JSONL input file (same row shape as
data/splits/test.jsonl: job_description, candidate_profile, master_resume,
supported_requirements, unsupported_requirements, target_role), writing a
combined output JSONL (input row + generated_resume + ats_report) and a
summary JSON mirroring training/evaluate_model.py's summary shape.

This is offline/batch only -- it does not touch app/core/llm_provider.py or
any FastAPI route. Local inference on this hardware is ~10-15s/generation,
too slow for the live request path, so this script exists for pre-computing
tailored resumes ahead of time rather than serving them on demand.

Usage:
    python batch_tailor.py --input ../data/splits/test.jsonl
    python batch_tailor.py --input jobs.jsonl --output experiments/batch_output.jsonl \
        --summary_output experiments/batch_summary.json --max_examples 5
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(THIS_DIR / "training"))
sys.path.insert(0, str(THIS_DIR / "evaluation"))

from generate import generate_resume, load_model  # noqa: E402


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=str, default="training/config.yaml")
    parser.add_argument("--adapter", type=str, default="experiments/lora_v1")
    parser.add_argument("--input", type=str, required=True, help="JSONL input path (test.jsonl row shape)")
    parser.add_argument("--output", type=str, default="experiments/batch_output.jsonl")
    parser.add_argument("--summary_output", type=str, default="experiments/batch_summary.json")
    parser.add_argument("--max_examples", type=int, default=None, help="debug: cap number of rows processed")
    parser.add_argument("--max_new_tokens", type=int, default=700)
    args = parser.parse_args()

    import yaml

    cfg = yaml.safe_load((THIS_DIR / args.config).read_text(encoding="utf-8"))

    import ats_eval  # noqa: E402

    input_path = THIS_DIR / args.input
    examples = load_jsonl(input_path)
    if args.max_examples:
        examples = examples[: args.max_examples]
    adapter_path = str((THIS_DIR / args.adapter).resolve())
    print(f"base_model={cfg['base_model']}, adapter={adapter_path}, input examples={len(examples)}")

    model, tokenizer = load_model(cfg["base_model"], adapter_path=adapter_path, quantization=cfg["quantization"])

    output_rows = []
    scores = []
    hallu_count = 0
    start = time.time()
    for i, ex in enumerate(examples):
        generated = generate_resume(model, tokenizer, ex, max_new_tokens=args.max_new_tokens)
        report = ats_eval.evaluate(
            generated_resume=generated,
            master_resume=ex["master_resume"],
            job_description=ex["job_description"],
            supported_requirements=ex.get("supported_requirements", []),
            unsupported_requirements=ex.get("unsupported_requirements", []),
        )
        report_dict = report.to_dict()
        scores.append(report_dict["ats_score"])
        if report_dict["hallucination"]["hallucination_detected"]:
            hallu_count += 1

        row = dict(ex)
        row["generated_resume"] = generated
        row["ats_report"] = report_dict
        output_rows.append(row)

        if (i + 1) % 10 == 0 or (i + 1) == len(examples):
            elapsed = time.time() - start
            print(f"[{i + 1}/{len(examples)}] ats_score={report_dict['ats_score']:.1f} elapsed={elapsed:.0f}s")

    elapsed_seconds = round(time.time() - start, 1)

    output_path = THIS_DIR / args.output
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for row in output_rows:
            f.write(json.dumps(row) + "\n")

    summary = {
        "model": cfg["base_model"],
        "adapter": adapter_path,
        "input": str(input_path),
        "n_processed": len(output_rows),
        "mean_ats_score": round(sum(scores) / len(scores), 2) if scores else 0.0,
        "min_ats_score": round(min(scores), 2) if scores else 0.0,
        "max_ats_score": round(max(scores), 2) if scores else 0.0,
        "n_hallucinated": hallu_count,
        "hallucination_rate": round(hallu_count / len(output_rows), 4) if output_rows else 0.0,
        "elapsed_seconds": elapsed_seconds,
    }

    summary_path = THIS_DIR / args.summary_output
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(json.dumps(summary, indent=2))
    print(f"saved output to {output_path}")
    print(f"saved summary to {summary_path}")


if __name__ == "__main__":
    main()
