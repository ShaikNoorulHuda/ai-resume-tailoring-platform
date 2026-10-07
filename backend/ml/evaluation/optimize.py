"""Iterative regenerate-and-rescore loop (spec: "max 3 iterations, stop on
ATS threshold / no unsupported claims / max iters").

Given one example, repeatedly calls generate.generate_resume (or, on a
retry after a flagged attempt, a locally-composed corrective prompt) and
re-scores the result with ats_eval.evaluate. Stops as soon as the resume is
"good enough" by either of two independent criteria, or after
max_iterations attempts regardless.

Deliberately does NOT touch training/prompt_format.py: the corrective
instruction for a retry is composed locally (see `_build_retry_messages`)
by taking the exact same chat messages prompt_format.to_chat_messages
produces and appending one extra sentence to the user turn. This keeps the
model's trained prompt format (system prompt + user_prompt layout) exactly
as-is -- optimize.py is a caller of that format, not an editor of it.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(THIS_DIR))
sys.path.insert(0, str(THIS_DIR.parent / "training"))

import ats_eval  # noqa: E402
from generate import generate_resume, load_model  # noqa: E402
from prompt_format import SYSTEM_PROMPT, to_chat_messages, user_prompt  # noqa: E402


def _build_retry_messages(example: dict, flagged_claims: list[str]) -> list[dict]:
    """Same messages as prompt_format.to_chat_messages(example,
    include_assistant=False), with one corrective sentence appended to the
    user turn naming exactly which unsupported claims the previous attempt
    made, so the model has a concrete list of what not to repeat."""
    base_user = user_prompt(example["job_description"], example["candidate_profile"], example["master_resume"])
    if flagged_claims:
        claims_list = ", ".join(flagged_claims)
        correction = (
            f"\n\nCORRECTION: Your previous attempt included unsupported claims that are not "
            f"in the master resume: {claims_list}. Do not repeat these. Only use skills, "
            f"technologies, employers, dates and numbers that already appear in the master resume."
        )
    else:
        correction = (
            "\n\nCORRECTION: Your previous attempt changed a date that appears in the master "
            "resume. Keep all dates exactly as they are in the master resume."
        )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": base_user + correction},
    ]


def _generate_from_messages(model, tokenizer, messages: list[dict], max_new_tokens: int = 700) -> str:
    """Same generation logic as generate.generate_resume, but takes an
    already-built messages list so a retry's corrective prompt can be
    generated without needing an `example`-shaped dict with a modified
    prompt_format.py."""
    import torch

    prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tokenizer(prompt, return_tensors="pt").to(model.device)
    with torch.no_grad():
        out = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            temperature=None,
            top_p=None,
            pad_token_id=tokenizer.pad_token_id,
        )
    generated = out[0][inputs["input_ids"].shape[1]:]
    return tokenizer.decode(generated, skip_special_tokens=True).strip()


def _is_factually_clean(report) -> bool:
    return not report.hallucination["hallucination_detected"] and report.dates_unchanged


def optimize(
    model,
    tokenizer,
    example: dict,
    max_iterations: int = 3,
    ats_threshold: float = 75.0,
) -> dict:
    """Repeatedly generate + re-score a tailored resume for `example`.

    Stops on whichever comes first:
      (a) ats_score >= ats_threshold
      (b) the resume is factually clean (no hallucination, dates unchanged)
          AND ats_score stopped improving vs. the previous iteration
      (c) max_iterations attempts have been made
    """
    iterations = []
    prev_score = None
    stopped_reason = "max_iterations"

    for i in range(max_iterations):
        if i == 0:
            generated = generate_resume(model, tokenizer, example)
        else:
            prev_report_dict = iterations[-1]["report"]
            flagged = prev_report_dict["hallucination"]["unsupported_claims"]
            messages = _build_retry_messages(example, flagged)
            generated = _generate_from_messages(model, tokenizer, messages)

        report = ats_eval.evaluate(
            generated_resume=generated,
            master_resume=example["master_resume"],
            job_description=example["job_description"],
            supported_requirements=example["supported_requirements"],
            unsupported_requirements=example["unsupported_requirements"],
        )
        report_dict = report.to_dict()
        iterations.append({
            "iteration": i + 1,
            "generated_resume": generated,
            "report": report_dict,
        })

        score = report.ats_score
        clean = _is_factually_clean(report)

        if score >= ats_threshold:
            stopped_reason = "ats_threshold"
            break
        if clean and prev_score is not None and score <= prev_score:
            stopped_reason = "factually_clean_no_improvement"
            break
        prev_score = score

    final = iterations[-1]
    return {
        "iterations": iterations,
        "final_resume": final["generated_resume"],
        "final_report": final["report"],
        "stopped_reason": stopped_reason,
        "n_iterations": len(iterations),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=str, default="../training/config.yaml")
    parser.add_argument("--adapter", type=str, default=None)
    parser.add_argument("--example_json", type=str, required=True)
    parser.add_argument("--max_iterations", type=int, default=3)
    parser.add_argument("--ats_threshold", type=float, default=75.0)
    parser.add_argument("--output", type=str, default="../experiments/optimize_output.json")
    args = parser.parse_args()

    import yaml

    cfg = yaml.safe_load((THIS_DIR / args.config).read_text(encoding="utf-8"))
    example = json.loads((THIS_DIR / args.example_json).read_text(encoding="utf-8"))

    adapter_path = str((THIS_DIR / args.adapter).resolve()) if args.adapter else None
    print(f"base_model={cfg['base_model']}, adapter={adapter_path}")

    model, tokenizer = load_model(cfg["base_model"], adapter_path=adapter_path, quantization=cfg["quantization"])

    start = time.time()
    result = optimize(
        model,
        tokenizer,
        example,
        max_iterations=args.max_iterations,
        ats_threshold=args.ats_threshold,
    )
    elapsed = time.time() - start
    result["elapsed_seconds"] = round(elapsed, 1)

    output_path = THIS_DIR / args.output
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    print(f"stopped_reason={result['stopped_reason']} n_iterations={result['n_iterations']} "
          f"final_ats_score={result['final_report']['ats_score']}")
    print(f"saved to {output_path}")


if __name__ == "__main__":
    main()
