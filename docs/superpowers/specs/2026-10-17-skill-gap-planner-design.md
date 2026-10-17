# Skill-Gap Planner + "Transit Map" video — Design

Date: 2026-10-17
Status: approved in brainstorming, awaiting spec review

## Problem

The platform scores the user against each job one at a time. It never answers the question across all of them:
which one skill, if I learned it, would move the most of my saved jobs into a band worth applying to?
`docs/master-prompt.md` lists Skill Gap Analysis as a planned feature that was never built.

## Goals

- Rank the skills the user's saved and applied jobs ask for, by how many of those jobs each skill would lift into
  Strong Match (70 or more) or Apply First (85 or more).
- Show the effect per job: score before and after, and the band move.
- Suggest a three-skill learning path, chosen greedily.
- Keep it honest:
  - every number is a counterfactual ("if you learned X");
  - the CV and profile are never changed;
  - skills the user already has go through the existing "I have this" attestation flow.

## Non-goals (v1)

- Course or resource recommendations, learning-time estimates.
- Changing scores of jobs on other pages.
- LLM calls. The planner reuses the deterministic matcher.
- Jobs from search results the user has not saved, applied to, or pasted.

## Scope of jobs

- Jobs with a `JobState` row for the user where `state = "saved"` or `application_status` is set, and whose
  `JobDescription.analysis` is present.
- The user's pasted or URL `JobDescription` rows that have `analysis`, including ones with no linked job.
- A job description is counted once. A pasted JD linked to a saved job is not counted twice.
- Jobs without an analysis are counted and reported as "N jobs not analysed yet", each with a link to analyse it.
  They are not scored.
- Capped at the 200 most recently updated. The cap is stated in the response.

## `backend/app/core/skill_gaps.py`

Pure functions on plain dicts; the API layer does the DB reads.

1. **`baseline(resume_profile, user_profile, jobs)`.** Calls `compute_job_match` for each job and records
   `overall_score` and band (`priority_for_score`).
2. **`candidate_skills(matches, resume_profile, limit=15)`.**
   - Takes requirements with `category` in {`skills`, `technology`} and `status == "missing"`.
   - Normalises them with the matcher's own `_normalize` and abbreviation handling, so "PyTorch" and
     "pytorch" merge.
   - Drops anything in `_flatten_skills(resume_profile)`.
   - Ranks by number of jobs asking and keeps the top 15.
   - For each skill, keeps up to 3 original requirement texts. These are the ad wording.
3. **`simulate(resume_profile, user_profile, jobs, skills)`.**
   - Works on a deep copy of the profile, with the skills added under a `skills["_planner"]` list.
   - Re-runs `compute_job_match` only for jobs whose requirements name one of the skills. A skill a job does not
     ask for cannot raise its score; a test checks this on a sample by re-scoring every job.
   - Returns the per-job before, after and band.
4. **`rank(…)`.** Each candidate skill gets:
   - `jobs_asking`;
   - `jobs_to_strong` (jobs that move from below 70 to 70 or more);
   - `jobs_to_apply_first` (jobs that move to 85 or more);
   - `avg_gain` over the jobs asking;
   - `band_moves` (job id, title, company, from, to, before, after);
   - `ad_wording`.

   Sort order: `jobs_to_strong`, then `avg_gain`, then the skill name.
5. **`learning_path(…, steps=3)`.**
   - Greedy: pick the top-ranked skill, add it to the copy, then re-rank the rest against the new baseline.
   - Each stop records the skill, its jobs newly at 70 or more, and the cumulative count.
   - Stops early when no remaining skill moves any job.

Performance budget: 100 jobs × 15 skills plus a 3-step path in under 2 s on this machine. If the first
measurement misses, cache each job's parsed analysis inside one request. No cross-request cache.

## API — `GET /api/skill-gaps`

- Auth required; reads only the caller's rows.
- The existing rate limiter applies.
- No resume profile: 409 with "Upload or build your resume first".
- No jobs in scope: 200 with empty lists and a hint to save jobs.

Response:

```json
{
  "jobs_considered": 42,
  "jobs_unanalysed": [{"id": "...", "title": "...", "analyse_url": "/job-descriptions/..."}],
  "capped": false,
  "current_bands": {"Apply First": 3, "Strong Match": 9, "Consider": 14, "Stretch": 11, "Low Match": 5},
  "skills": [{"skill": "kubernetes", "jobs_asking": 12, "jobs_to_strong": 5, "jobs_to_apply_first": 1,
              "avg_gain": 6.4, "band_moves": [...], "ad_wording": ["Experience deploying on Kubernetes", "..."]}],
  "path": [{"skill": "kubernetes", "new_strong": 5, "cumulative_strong": 14}]
}
```

The schema is defined in `schemas/skill_gaps.py`. The router `api/skill_gaps.py` is registered in `main.py`.

## Frontend — Skill Planner page

`frontend/src/app/(app)/skill-planner/page.tsx`, with a sidebar item "Skill Planner" placed after "Applications".

- **Header line:** "If you learned one more skill, which jobs would move?" Below it, the current band counts.
- **Ranked list.** One horizontal bar per skill, showing jobs moved to Strong Match. A muted bar shows jobs
  asking. The list can be selected with the keyboard.
- **Detail panel** for the selected skill:
  - the band-move table (job, before, after, band chips);
  - the ad wording, quoted;
  - an "I already have this" link to the profile's skill-evidence editor (existing flow).
- **Path strip.** Three stops joined by a line. Each stop shows its skill and "+N jobs at Strong Match".
- **Unanalysed notice** with links.
- **States:** empty, no resume and error.
- Uses the existing UI kit and tokens. The transit-map look is for the video only.

## Honesty rules

- Copy says "if you learned" and "would", never "you match".
- Nothing on this page writes to the profile or CV. A test asserts the profile row is unchanged after the call.
- A skill is excluded only when the matcher already sees it. Skills the user has but has not written down are
  added through "I have this", which already has its own rules.

## Testing

- **Unit (`tests/test_skill_gaps.py`)** on fixture jobs:
  - candidate extraction, synonym merge and owned-skill exclusion;
  - simulated gain equals a full re-score;
  - unrelated jobs are unchanged;
  - band moves;
  - greedy path order and early stop;
  - the 200 cap;
  - the profile is not mutated.
- **API:**
  - auth required;
  - user isolation (user B never sees user A's jobs);
  - 409 with no resume;
  - empty state;
  - response shape.
- **Performance:** 100 jobs × 15 skills plus the path in under 2 s (marked test).
- **Frontend:**
  - vitest for the page (list, selection, empty and no-resume states);
  - one Playwright spec: log in, open Skill Planner, select a skill, see the band moves.
- `scripts\check.ps1` stays green (1019 pytest, tsc, eslint, 145 vitest, next build before this change).

## Video — "Transit Map" (`video/SkillPlanner-Motion.mp4`, ~90 s, 1920×1080, voiced)

Audience: employers and recruiters. Its look is unrelated to the existing 3-minute video.

**Reuse:**

- `video/render.py`, `video/narrate.py` and the `NARRATION_SCRIPT.md` format, used as they are;
- the `seek / DURATION / READY` + `SCENES` + `CUES` scaffold from `career-intel-3min.html`;
- Piper `en_GB-cori-high` in a reinstalled Python 3.11 venv.

**Look:**

- Off-white background; Beck-style lines at 45° and 90°, one bold colour per skill.
- Stations are white dots with dark rings. Typeface is Overpass.
- A station fills with its band colour when its job crosses into Strong Match.

**Scenes:**

1. "A CV can't say everything. Which one skill is worth learning next?"
2. The user's saved jobs appear as stations, grouped by current band.
3. One skill line is drawn through the jobs that ask for it. Stations re-score, counting up, and light up when
   they cross 70.
4. The three-stop learning path appears as a route with cumulative counts.
5. Honesty: "It never edits your CV. Only skills you confirm count." The "I have this" flow is shown.
6. A real Skill Planner screenshot, taken with Playwright from the running app.
7. Proof (test counts, under-2 s planner) and the close card with the stack.

**Rules:**

- Every number comes from a real `/api/skill-gaps` response, saved to `video/data/skill_gaps.json`. It is taken
  from a local account with real saved jobs; demo jobs are acceptable if that account has too few.
- Illustrative elements are labelled.
- The script is written first, and scenes are timed to the narration.
- Eight stills are reviewed before the full render.
