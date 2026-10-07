# Test Cases — Curated Held-Out Set

This directory contains **30 curated, human-readable test cases** for manual QA and
demoing the resume-tailoring system. These are **not** used in automated training or
evaluation — they exist so a person can open a single file and read the job
description, candidate profile, master resume, requirement breakdown, and reference
tailored resume without parsing JSONL.

The full machine-readable held-out set (133 examples) lives at
`data/splits/test.jsonl` — these 30 cases are a diverse subset drawn directly from it,
with every field copied verbatim (no paraphrasing, no fabricated content).

## Contents

- `case_001.md` – `case_030.md`: one file per case, each with a `# Test Case NNN —
  <target_role>` header and sections for Job Description, Candidate Profile, Master
  Resume, Requirements, Supported Requirements, Unsupported Requirements, and a
  Reference Tailored Resume (labeled as ground truth from the dataset, not a target
  for the model to reproduce verbatim).

Each file's header notes the source line index (0-based) in `data/splits/test.jsonl`
and the unsupported-requirement count, so any case can be traced back to its raw
record.

## Role spread (9 target roles, 30 cases)

| Target Role | Cases |
|---|---|
| AI Engineer | 4 |
| BI Analyst | 4 |
| Data Analyst | 4 |
| Data Engineer | 3 |
| Data Scientist | 3 |
| LLM Engineer | 3 |
| ML Engineer | 3 |
| MLOps Engineer | 3 |
| NLP Engineer | 3 |

## Unsupported-requirement spread

Within every role, cases were chosen to span the low, mid, and high end of that role's
`unsupported_requirements` count (adversarial/hallucination-resistance cases are best
demonstrated where unsupported requirements are present — i.e. the model must decline
to fabricate evidence for them rather than paper over the gap):

| Unsupported requirement count | Cases |
|---|---|
| 3 (low) | 11 |
| 4 (mid) | 8 |
| 5 (high) | 11 |

Range across the full 133-example test set is 3–5 unsupported requirements per case,
so "low" and "high" here are relative to that set's actual distribution, not absolute
extremes.
