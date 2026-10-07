# Dataset investigation

Checked the four datasets named in the brief, via `datasets.load_dataset(..., streaming=True)` + `HfApi().dataset_info(...)`, 2026-09-18.

| Dataset | Schema | License | Verdict |
|---|---|---|---|
| `MikePfunk28/resume-training-dataset` | unknown | unknown | **Excluded** — gated, requires HF auth we don't have. Not accessible. |
| `C0ldSmi1e/resume-dataset` | `id, category, skills, education, experience, text, html` — real resumes across job categories (advocate, HR, teacher, engineering, ...) | apache-2.0 | **Excluded from SFT pairs** — no job description field and no tailored-resume target, so it cannot supply `(jd, resume) -> tailored_resume` examples. Also skews non-technical (categories are mostly legal/HR/healthcare, not AI/ML/data roles this product targets). Kept as a style reference only (see below), not fed into training. |
| `med2425/resume-job-fit-merged-v1` | `resume, jd, label (Potential Fit/No Fit), source, resume_domain, jd_domain` | **none declared** | **Excluded** — no license means no safe basis for commercial use or redistribution of derived weights. Also wrong task shape: it's a binary fit classifier, not a generation target (no tailored resume). |
| `opensporks/resumes` | `pdf (binary), label` | cc0-1.0 | **Excluded** — appears to be resume-vs-not-resume document classification data (label is 0/1, no text extracted, no JD). Wrong task entirely. |

## Conclusion

None of the four candidates contain the one thing this project actually needs to train on: a `(job_description, candidate_profile, master_resume) -> tailored_resume` triple with a clear supported/unsupported skill split. This is not surprising — "tailor a resume to a JD without inventing facts" is a narrow, safety-constrained task that public resume datasets (built for classification/parsing/matching) don't target.

**Decision:** build a synthetic dataset (`build_synthetic_data.py`) rather than force-fit an unsuitable public dataset. This is explicitly sanctioned by the brief (section 6) when public data doesn't cover the target task, and it has one major advantage here: because we generate both the candidate's true evidence and the JD's requirements, we know with certainty which requirements are supported and which aren't — so the training data can *teach* the unsupported case, rather than relying on scraped web resumes that all quietly assume "you're a good fit."

`C0ldSmi1e/resume-dataset`'s real bullet phrasing (apache-2.0, so safe to read from) is used non-generatively: `build_synthetic_data.py` samples a handful of its technology/engineering-category bullets purely to keep the synthetic bullet templates' *prose style* realistic, not as training pairs.
