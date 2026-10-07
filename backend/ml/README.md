# Resume-Tailoring LoRA Fine-Tune

This is a real QLoRA fine-tune of `Qwen/Qwen2.5-1.5B-Instruct` for evidence-grounded
resume tailoring — not a prompt wrapper around an API model. It trains a LoRA
adapter that learns to rewrite a candidate's resume for a specific job description
while refusing to invent experience, technologies, dates, employers, or
qualifications the candidate doesn't actually have.

It reuses production grounding/scoring logic rather than reinventing it:
`evaluation/ats_eval.py` imports `app.core.ats_score.ACTION_VERBS` (the backend's
own bullet-quality vocabulary) so "does this read like a strong bullet" is judged
identically here and in the live `/api/resume` ATS check, and `evaluation/_paths.py`
puts the FastAPI backend package on `sys.path` specifically so this stays true
instead of drifting into a second implementation.

## Directory layout

```
data/
  skill_bank.py          per-role skill pools, bullet templates, metrics (9 roles)
  build_synthetic_data.py generates the JD -> candidate -> tailored-resume triples
  clean_dataset.py       dedupes, splits 70/15/15 by (role, candidate) group, leakage check
  synthetic/              generated raw dataset
  splits/                 train.jsonl / val.jsonl / test.jsonl
training/
  config.yaml             single source of truth for base model, LoRA, quantization, training args
  prompt_format.py        shared system prompt + chat formatting (training AND inference use this)
  train_lora.py           QLoRA training loop
  generate.py             shared model loading + generation (baseline_eval and evaluate_model both use it)
  baseline_eval.py        zero-shot eval of the base model over test.jsonl
  evaluate_model.py       eval of base+adapter over test.jsonl, writes comparison.json against baseline
  inference.py            single ad-hoc "tailor this one resume" CLI + HTML report
evaluation/
  ats_eval.py             combined 0-100 ATS score: keyword + semantic + hallucination gate + bullet quality
  hallucination_check.py  unsupported-claim / modified-fact / date-tamper detection
  keyword_metrics.py      precision/recall/F1 against supported/unsupported requirement lists
  semantic_metrics.py     semantic coverage of JD requirements
  optimize.py             iterative regenerate-until-good-enough loop built on ats_eval
experiments/
  baseline_results.json, finetuned_results.json, comparison.json
  lora_v1/                the trained adapter + training_metadata.json + checkpoints
                          (weights, tokenizer.json and optimizer state are NOT in git --
                          ~250MB; step 3 below regenerates them. Configs, training_metadata.json
                          and checkpoint-105/trainer_state.json are committed.)
batch_tailor.py           offline batch inference CLI (see "Batch inference" below)
tests/                    pytest suite (13 tests)
test_cases/                30 curated human-readable QA cases
DATASETS.md               why 4 public resume datasets were rejected and synthetic data was built instead
```

## Setup / hardware requirements

Verified working configuration on this machine:

- GPU: NVIDIA GeForce RTX 5060 Laptop GPU, 8.5GB VRAM
- CUDA 12.8 (sm_120 / Blackwell)
- torch 2.11.0+cu128
- 4-bit QLoRA (NF4, double quant, bf16 compute) is what makes fine-tuning fit in
  8.5GB VRAM at all — full fp16 fine-tuning of a 1.5B model's optimizer states
  alone would exceed available VRAM once activations and gradients are added.
- `training/generate.py` and `training/baseline_eval.py` refuse to run without a
  visible CUDA device (`No CUDA device visible; refusing to run 4-bit eval on CPU`)
  rather than silently producing misleading timings.

## How to reproduce

```bash
# 1. Generate the synthetic dataset (seeded, reproducible with --seed 13)
python data/build_synthetic_data.py --n-per-role 90 --seed 13 --out data/synthetic/synthetic_dataset.jsonl

# 2. Dedupe + split 70/15/15, grouped by (target_role, candidate) to prevent leakage
python data/clean_dataset.py --in-path synthetic/synthetic_dataset.jsonl --out-dir splits --seed 13

# 3. Train the LoRA adapter (QLoRA, config in training/config.yaml)
python training/train_lora.py --config config.yaml

# 4. Zero-shot baseline (base model, no adapter) — must run before looking at fine-tuned results
python training/baseline_eval.py --config config.yaml

# 5. Fine-tuned eval + comparison against the baseline (refuses to run without baseline_results.json)
python training/evaluate_model.py --config config.yaml --adapter ../experiments/lora_v1
```

## How to run inference

**Single resume** (ad-hoc, writes JSON + an HTML evaluation report):

```bash
python training/inference.py --example_json path/to/example.json
# or
python training/inference.py --job_description_file jd.txt --candidate_profile_file profile.txt --master_resume_file resume.txt
```

**Batch** (`batch_tailor.py`, project root):

```bash
python batch_tailor.py --input data/splits/test.jsonl --output experiments/batch_output.jsonl
```

This is **offline/batch only**. It is not wired into `app/core/llm_provider.py` or
any FastAPI route, and does not touch the live request path. Local inference on
this hardware runs at roughly 10-15 seconds per generation (consistent with the
`elapsed_seconds` figures in `experiments/comparison.json`: 1793.8s / 133 examples
≈ 13.5s/example baseline, 1547.2s / 133 ≈ 11.6s/example fine-tuned) — too slow for
a live request, so this script exists to pre-compute tailored resumes ahead of
time rather than serve them on demand. This was an explicit scope decision, not
an oversight.

## How to run tests

```bash
pytest tests/
```

13 tests, all passing. Coverage includes the three required adversarial
hallucination cases (`test_kubernetes_required_candidate_has_none`,
`test_ten_years_required_candidate_has_three`, `test_phd_preferred_candidate_has_msc`),
plus a clean-pass-through case, date-tampering detection, a subset-years check, and
the `ats_eval` 40-point hallucination gate (any detected hallucination or changed
date caps the composite ATS score at 40, regardless of keyword/semantic quality).

## Results: baseline vs. fine-tuned

Both runs evaluated over the same 133-example held-out test set
(`data/splits/test.jsonl`), same `ats_eval.evaluate()` scoring. Source:
`experiments/comparison.json`.

| Metric | Baseline (zero-shot) | Fine-tuned (lora_v1) | Delta |
|---|---|---|---|
| Mean ATS score | 65.46 | 77.26 | +11.80 |
| Min ATS score | 40.00 | 40.00 | — |
| Max ATS score | 94.00 | 95.71 | +1.71 |
| Hallucinated examples | 52 / 133 | 4 / 133 | -48 |
| Hallucination rate | 39.10% | 3.01% | -36.09 pp |
| Eval wall time | 1793.8s | 1547.2s | -246.6s |

Training run (`experiments/lora_v1/training_metadata.json`):

- 558 train examples / 119 val examples (of 810 total synthetic examples, 70/15/15 split)
- QLoRA 4-bit NF4, LoRA r=16, alpha=32, dropout=0.05, target modules
  `q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj` (all attention + MLP proj layers)
- 3 epochs, 105 steps total, batch size 2 × grad accumulation 8, lr 2e-4 cosine schedule
- `train_runtime_seconds`: 1681.5 (~28 minutes)
- `final_train_loss`: 0.4365 (from `training_metadata.json`); the checkpoint-105
  `trainer_state.json` log shows loss falling from 1.778 at step 10 to 0.180 at
  step 100, with `eval_loss` 0.234 → 0.188 → 0.188 across the three eval checkpoints
  (steps 50/100/105) and `eval_mean_token_accuracy` rising from 0.924 to 0.933
- GPU: NVIDIA GeForce RTX 5060 Laptop GPU

## Known limitations

- **Hallucination rate is not zero.** 4 of 133 held-out examples (3.0%) still
  produced a detected hallucination or a modified date after fine-tuning. This is
  a large improvement over the 39.1% baseline rate, not an elimination of the
  failure mode. Every generation should still be treated as requiring human
  review, not as guaranteed-safe output.
- **1.5B model capability ceiling.** Qwen2.5-1.5B-Instruct was chosen because it
  is the smallest model in the Qwen2.5 family with reliable structured
  instruction-following on this hardware (see `training/config.yaml`), not because
  it is the strongest available model. A larger base model would likely do better
  on both ATS score and hallucination rate, at a VRAM/latency cost this hardware
  can't absorb.
- **Synthetic-data-only training set.** All 810 training/eval examples come from
  `data/build_synthetic_data.py`'s procedural generator (see `DATASETS.md` for why
  four public resume datasets were rejected). Real-world resumes and job
  descriptions are messier, more varied in structure, and cover phrasing patterns
  the synthetic generator doesn't produce; performance on real user data has not
  been separately measured.
- **Offline/batch integration only.** As described above, this adapter is not
  wired into the live app. Bringing it into the hot request path would require
  either a much faster inference setup or an async/pre-computation UX, neither of
  which is built here.
