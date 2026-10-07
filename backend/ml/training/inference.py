"""Ad-hoc single-resume inference CLI: load the base model + LoRA adapter,
tailor one resume for one job, score it with evaluation/ats_eval.py, and
write both a machine-readable JSON result and a human-readable HTML report.

Not for batch evaluation (see evaluation/evaluate_model.py for that) -- this
is for a real one-off "tailor my resume for this job" run.

Usage:
    python inference.py --example_json ../data/splits/test.jsonl.sample.json
    python inference.py --job_description_file jd.txt --candidate_profile_file profile.txt --master_resume_file resume.txt
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate import generate_resume, load_model  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluation"))
from ats_eval import evaluate  # noqa: E402

THIS_DIR = Path(__file__).resolve().parent


def _load_example(args: argparse.Namespace) -> dict:
    if args.example_json:
        example = json.loads(Path(args.example_json).read_text(encoding="utf-8"))
        example.setdefault("supported_requirements", [])
        example.setdefault("unsupported_requirements", [])
        return example

    if not (args.job_description_file and args.candidate_profile_file and args.master_resume_file):
        raise SystemExit(
            "Provide either --example_json, or all three of "
            "--job_description_file / --candidate_profile_file / --master_resume_file."
        )

    return {
        "job_description": Path(args.job_description_file).read_text(encoding="utf-8"),
        "candidate_profile": Path(args.candidate_profile_file).read_text(encoding="utf-8"),
        "master_resume": Path(args.master_resume_file).read_text(encoding="utf-8"),
        "supported_requirements": [],
        "unsupported_requirements": [],
    }


def _render_html(resume_text: str, report: dict, degenerate_scoring: bool, timestamp: str) -> str:
    hallu = report["hallucination"]
    kw = report["keyword"]
    sem = report["semantic"]
    note = (
        "<p class=\"note\"><strong>Note:</strong> no supported/unsupported requirement split was "
        "provided, so keyword precision/recall and hallucination coverage were scored against an "
        "empty requirement list -- these numbers are degenerate and should not be trusted as a real "
        "quality signal for this run.</p>"
        if degenerate_scoring
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Tailored Resume Evaluation Report</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, Arial, sans-serif; max-width: 860px; margin: 40px auto; padding: 0 16px; color: #1a1a1a; line-height: 1.5; }}
  h1 {{ font-size: 22px; }}
  h2 {{ font-size: 17px; margin-top: 32px; border-bottom: 1px solid #ddd; padding-bottom: 4px; }}
  .meta {{ color: #666; font-size: 13px; }}
  .score {{ font-size: 36px; font-weight: bold; }}
  .resume {{ white-space: pre-wrap; background: #f7f7f7; border: 1px solid #ddd; border-radius: 6px; padding: 16px; font-size: 14px; }}
  table {{ border-collapse: collapse; width: 100%; }}
  td, th {{ border: 1px solid #ddd; padding: 6px 10px; text-align: left; font-size: 13px; }}
  .flag-true {{ color: #b00020; font-weight: bold; }}
  .flag-false {{ color: #0a7a2f; font-weight: bold; }}
  .note {{ background: #fff8e1; border: 1px solid #f0d98c; border-radius: 6px; padding: 10px; font-size: 13px; }}
  ul {{ margin: 4px 0; }}
</style>
</head>
<body>
<h1>Tailored Resume Evaluation Report</h1>
<p class="meta">Generated {timestamp}</p>
{note}
<h2>ATS Score</h2>
<div class="score">{report["ats_score"]}</div>

<h2>Hallucination Check</h2>
<p>Detected: <span class="flag-{str(hallu["hallucination_detected"]).lower()}">{hallu["hallucination_detected"]}</span></p>
<table>
<tr><th>Field</th><th>Value</th></tr>
<tr><td>Unsupported claims</td><td>{", ".join(hallu["unsupported_claims"]) or "-"}</td></tr>
<tr><td>Modified facts</td><td>{", ".join(hallu["modified_facts"]) or "-"}</td></tr>
<tr><td>Novel tech terms</td><td>{", ".join(hallu["novel_tech_terms"]) or "-"}</td></tr>
<tr><td>Risk score</td><td>{hallu["risk_score"]}</td></tr>
</table>
<p>Dates unchanged: <span class="flag-{str(not report["dates_unchanged"]).lower()}">{report["dates_unchanged"]}</span></p>

<h2>Keyword Coverage</h2>
<table>
<tr><th>Precision</th><th>Recall</th><th>F1</th></tr>
<tr><td>{kw["precision"]}</td><td>{kw["recall"]}</td><td>{kw["f1"]}</td></tr>
</table>
<p>True positives: {", ".join(kw["true_positives"]) or "-"}</p>
<p>False positives: {", ".join(kw["false_positives"]) or "-"}</p>
<p>False negatives: {", ".join(kw["false_negatives"]) or "-"}</p>

<h2>Semantic Coverage</h2>
<pre>{json.dumps(sem, indent=2)}</pre>

<h2>Bullet Quality</h2>
<p>{report["bullet_quality"]}</p>

<h2>Tailored Resume</h2>
<div class="resume">{resume_text}</div>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=str, default="config.yaml")
    parser.add_argument("--adapter", type=str, default="../experiments/lora_v1")
    parser.add_argument("--example_json", type=str, default=None,
                         help="JSON file with job_description/candidate_profile/master_resume "
                              "(and optionally supported_requirements/unsupported_requirements)")
    parser.add_argument("--job_description_file", type=str, default=None)
    parser.add_argument("--candidate_profile_file", type=str, default=None)
    parser.add_argument("--master_resume_file", type=str, default=None)
    parser.add_argument("--max_new_tokens", type=int, default=700)
    parser.add_argument("--output_dir", type=str, default="../experiments/inference_output/")
    args = parser.parse_args()

    import yaml

    cfg = yaml.safe_load((THIS_DIR / args.config).read_text(encoding="utf-8"))
    example = _load_example(args)
    degenerate_scoring = not example["supported_requirements"] and not example["unsupported_requirements"]

    model, tokenizer = load_model(cfg["base_model"], args.adapter, cfg.get("quantization"))
    resume_text = generate_resume(model, tokenizer, example, max_new_tokens=args.max_new_tokens)

    report = evaluate(
        generated_resume=resume_text,
        master_resume=example["master_resume"],
        job_description=example["job_description"],
        supported_requirements=example["supported_requirements"],
        unsupported_requirements=example["unsupported_requirements"],
    ).to_dict()

    timestamp = datetime.now(timezone.utc).isoformat()
    output_dir = (THIS_DIR / args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    result = {
        "tailored_resume": resume_text,
        "ats_report": report,
        "degenerate_scoring": degenerate_scoring,
        "timestamp": timestamp,
        "adapter": args.adapter,
        "base_model": cfg["base_model"],
    }
    (output_dir / "tailored_resume.json").write_text(json.dumps(result, indent=2), encoding="utf-8")

    html = _render_html(resume_text, report, degenerate_scoring, timestamp)
    (output_dir / "eval_report.html").write_text(html, encoding="utf-8")

    print(f"ATS score: {report['ats_score']}")
    print(f"Hallucination detected: {report['hallucination']['hallucination_detected']}")
    if degenerate_scoring:
        print("NOTE: no requirement split supplied -- keyword/hallucination coverage is degenerate.")
    print(f"Wrote {output_dir / 'tailored_resume.json'}")
    print(f"Wrote {output_dir / 'eval_report.html'}")


if __name__ == "__main__":
    main()
