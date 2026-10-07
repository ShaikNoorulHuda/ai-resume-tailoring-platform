# Model Card: Resume-Tailoring LoRA Adapter (`lora_v1`)

## Model description

`lora_v1` is a LoRA adapter (r=16, alpha=32, dropout=0.05, applied to
`q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj`) trained on top of the
frozen base model `Qwen/Qwen2.5-1.5B-Instruct`, loaded in 4-bit NF4 QLoRA at
training time. Given a job description, a candidate profile, and the candidate's
master resume, it generates a rewritten, ATS-optimized resume that is constrained
to only rephrase and reorder evidence already present in the master resume — it is
trained not to add skills, technologies, employers, dates, certifications, or
numerical achievements the candidate doesn't already have.

This is a genuine parameter fine-tune of an open-weight model, not a system-prompt
wrapper around a larger hosted model.

## Intended use

Offline/batch resume-tailoring assistance for a candidate applying to a specific
job. Intended workflow: generate a tailored draft with `batch_tailor.py` or
`training/inference.py`, then a human reviews the output (and the accompanying
`ats_eval` report, including its hallucination-check section) before it is used.

**This model is not intended for autonomous or unsupervised use.** It is not wired
into the live FastAPI request path (see `README.md`, "Batch inference"); every
generation in this repo's design is meant to reach a human reviewer before being
sent anywhere. Out-of-scope uses include: generating a resume that is submitted
without review, generating resumes for a candidate profile the operator hasn't
verified, or using the model's output as a substitute for the candidate's own
attestation of their experience.

## Training data

810 synthetic examples spanning 9 target roles (AI Engineer, BI Analyst, Data
Analyst, Data Engineer, Data Scientist, LLM Engineer, ML Engineer, MLOps Engineer,
NLP Engineer), generated procedurally by `data/build_synthetic_data.py` from
per-role skill pools and bullet templates in `data/skill_bank.py`. Each example is
a `(job_description, candidate_profile, master_resume, supported_requirements,
unsupported_requirements, tailored_resume)` tuple where the supported/unsupported
requirement split is exact by construction (the generator knows the candidate's
true skill set because it created it), rather than inferred after the fact. Split
70/15/15 into 558 train / 119 val / 133 test examples by `data/clean_dataset.py`,
grouped by `(target_role, candidate)` identity before splitting so no candidate
identity straddles two splits (leakage check enforced at split time, raises on
violation).

Four public resume datasets were evaluated and rejected before building this
synthetic set — none paired a job description with a candidate resume *and* a
factually-constrained tailored-resume target. Full reasoning and per-dataset
verdicts are in `DATASETS.md`.

## Training procedure

- Base model: `Qwen/Qwen2.5-1.5B-Instruct`
- Method: QLoRA — base weights loaded 4-bit NF4 (double quantization, bf16 compute
  dtype), LoRA adapters trained in bf16
- LoRA config: r=16, alpha=32, dropout=0.05, bias=none, target modules =
  `q_proj, k_proj, v_proj, o_proj, gate_proj, up_proj, down_proj` (all
  attention + MLP projection layers), task type `CAUSAL_LM`
- Training args: 3 epochs, per-device batch size 2, gradient accumulation 8
  (effective batch 16), learning rate 2e-4, cosine schedule, warmup ratio 0.03,
  max sequence length 1536, optimizer `paged_adamw_8bit`, gradient checkpointing on
- Data: 558 train examples / 119 val examples
- Seed: 13
- Hardware: NVIDIA GeForce RTX 5060 Laptop GPU, 8.5GB VRAM, CUDA 12.8 (sm_120 /
  Blackwell), torch 2.11.0+cu128
- Wall-clock training time: 1681.5 seconds (~28 minutes), 105 total steps
- Final train loss: 0.4365
- Training curve (from `trainer_state.json`, `log_history`): loss fell from 1.778
  (step 10) to 0.180 (step 100); `eval_loss` was 0.234 at step 50, 0.188 at step
  100, 0.188 at step 105 (end of training); `eval_mean_token_accuracy` rose from
  0.924 to 0.933 over the same three eval checkpoints

Source for all figures above: `experiments/lora_v1/training_metadata.json` and
`experiments/lora_v1/checkpoint-105/trainer_state.json`.

## Evaluation results

Evaluated on a 133-example held-out test split, scored by `evaluation/ats_eval.py`
(a composite of keyword precision/recall/F1, semantic requirement coverage, bullet
quality, and a hallucination gate that caps the score at 40 if any unsupported
claim or modified date is detected). Source: `experiments/comparison.json`.

| Metric | Baseline (no adapter) | Fine-tuned (`lora_v1`) | Delta |
|---|---|---|---|
| Mean ATS score | 65.46 | 77.26 | +11.80 |
| Min ATS score | 40.00 | 40.00 | — |
| Max ATS score | 94.00 | 95.71 | +1.71 |
| Hallucinated examples (of 133) | 52 | 4 | -48 |
| Hallucination rate | 39.10% | 3.01% | -36.09 pp |

The base model with no adapter is the "baseline" row above (same model weights,
same prompt format, no LoRA attached) — this isolates the effect of the fine-tune
itself rather than comparing against a different model family.

Test coverage also includes 13 pytest unit tests (`tests/`) exercising the
hallucination-detection and ATS-gate logic directly, including three adversarial
cases (Kubernetes required / candidate has none; 10 years required / candidate has
3; PhD preferred / candidate has MSc) and 30 curated held-out cases in
`test_cases/` for manual review.

## Limitations and biases

- Training and evaluation data is entirely synthetic, generated from a fixed set
  of 9 role templates, skill pools, and bullet-phrasing templates. It may not
  reflect the structural or phrasing diversity of real-world resumes and job
  postings, and the model's behavior on real user data outside these 9 roles has
  not been measured.
- 1.5B parameters is a small model. It was chosen for what fits in 8.5GB VRAM on
  the available hardware with reliable structured-output following, not for
  maximum capability; a larger model would likely perform better on both axes
  measured here.
- English-only; no evaluation of non-English resumes or job descriptions was
  performed.
- Evaluated only on the 9 synthetic role categories listed above (AI/ML/data/BI
  roles); performance on resumes for roles outside this set is unknown.

## Ethical considerations

The entire design goal of this model is the opposite of fabricating candidate
qualifications: it is trained and gated specifically to refuse to invent
experience, skills, employers, dates, or credentials the candidate doesn't already
have, and the `ats_eval` hallucination gate caps the score of any generation that
does so. The fine-tuned hallucination rate (3.01%, 4/133) is a large improvement
over the un-tuned baseline (39.10%, 52/133) but is **not zero**. This adapter must
not be used to generate resume content that gets submitted to an employer without
a human reviewing it against the candidate's actual background first — that
review step is a required part of the intended workflow, not optional hardening.
