"""Build the Transit Map video's cues, data file and narration script from
the captured JSON, so every number on screen and in the voice-over comes
from a real /api/skill-gaps response (video/data/skill_gaps.json) and the
test runners' own counts (video/data/proof.json).

  C:\\Python314\\python.exe video\\skill-planner\\build_data.py

Writes video/data/cues.json (narrate.py --cues), video/data/
skill-planner-data.js (loaded by video/skill-planner.html) and
video/SKILL_PLANNER_SCRIPT.md. Edit this file, not the outputs.
"""
import json
from pathlib import Path

VIDEO = Path(__file__).resolve().parents[1]
DATA = VIDEO / "data"
DURATION = 92.0
SCENES = [
    {"id": "s1", "a": 0.0, "b": 9.4, "name": "Question"},
    {"id": "s2", "a": 9.0, "b": 22.4, "name": "Your jobs"},
    {"id": "s3", "a": 22.0, "b": 46.4, "name": "One skill"},
    {"id": "s4", "a": 46.0, "b": 60.4, "name": "The route"},
    {"id": "s5", "a": 60.0, "b": 72.4, "name": "Honesty"},
    {"id": "s6", "a": 72.0, "b": 80.4, "name": "In the app"},
    {"id": "s7", "a": 80.0, "b": 92.01, "name": "Proof"},
]
WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def word(n: int) -> str:
    return WORDS[n] if 0 <= n < len(WORDS) else str(n)


def count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def cv_phrase(source: dict) -> str:
    """What the demo jobs were scored against, worded from the capture's own
    record of the trimmed demo CV (never from a typed list of skills)."""
    # Only the skills lists were trimmed; experience and project text still mention
    # them, so never say the skills were taken out of the CV as a whole.
    removed = source["trimmed_skills"]  # KeyError on purpose: the capture must say what was trimmed
    if not removed:
        return "a demo CV"
    return f"a demo CV with {word(len(removed))} skill{'s' if len(removed) != 1 else ''} taken off its skills list"


def build_cues(resp: dict, proof: dict, source: dict) -> list[list]:
    n = resp["jobs_considered"]
    strong_now = resp["current_bands"]["Apply First"] + resp["current_bands"]["Strong Match"]
    assert resp["skills"] and resp["path"], "capture has no ranked skill or no path; see Task 9 Step 6"
    top, path = resp["skills"][0], resp["path"]
    route = ", then ".join(stop["skill"] for stop in path)
    steps = len(path)
    final = path[-1]["cumulative_strong"]
    who = (
        f"{n} of the app's demo job listings, scored against {cv_phrase(source)}."
        if source["demo_jobs"]
        else f"Here are {n} real jobs from one account: saved, applied to, or pasted in."
    )
    if top["jobs_to_strong"] >= 1:
        # "N of the M jobs that ask for it" is only true if every lifted job asks for the skill.
        # band_moves lists every asking job plus any other job whose score changed, so it is
        # exactly the asking jobs when the two counts match.
        assert top["jobs_to_strong"] <= top["jobs_asking"] and len(top["band_moves"]) == top["jobs_asking"], (
            f"{top['skill']}: a lifted job may not ask for it ({top['jobs_to_strong']} lifted, "
            f"{top['jobs_asking']} asking, {len(top['band_moves'])} moved); reword the top line")
        top_line =(f"Learning {top['skill']} would lift {top['jobs_to_strong']} of the "
                    f"{count(top['jobs_asking'], 'job')} that ask for it from below Strong Match to Strong Match or higher.")
    else:
        top_line = (f"Learning {top['skill']} would raise the {count(top['jobs_asking'], 'job')} that ask for it "
                    f"by {top['avg_gain']} points on average.")
    route_line = (f"{route}: {final} jobs at Strong Match or better, up from {strong_now}."
                  if final > strong_now
                  else f"{route}: still {final} jobs at Strong Match or better, from {strong_now} today.")
    if steps > 1 and final > strong_now and path[0]["cumulative_strong"] == final:
        # Later stops add no new Strong Match job here; say so rather than imply they do.
        route_line += f" {path[0]['skill']} alone gets there."
    return [
        [0.6, 4.4, "A CV can't say everything."],
        [4.6, 8.6, "So which one skill is worth learning next?"],
        [9.2, 15.7, who],
        [15.9, 22.2, f"Each one is a station, grouped by how well the CV fits today. "
                     f"{strong_now} are at Strong Match or better."],
        [22.4, 27.4, "The planner takes each skill the ads ask for that the CV doesn't list,"],
        [27.6, 34.4, "and re-scores the jobs that ask for it with the same matcher, as if the CV listed it."],
        [34.6, 40.8, top_line],
        [41.4, 45.9, "No guesswork: every number is the matcher's own score, recomputed."],
        [46.4, 52.0, f"Then it plans a route: {word(steps)} "
                     f"skill{'s' if steps != 1 else ''}, chosen one at a time."],
        [52.2, 59.4, route_line],
        [60.4, 65.2, "It never edits your CV. Only skills you confirm count."],
        [65.4, 71.6, "Already know one? Say where you used it, with the existing \u201cI have this\u201d flow."],
        [72.4, 79.4, "This is the Skill Planner in the running app, on the same data."],
        [80.0, 86.5, f"Tests: {proof['backend_tests_passed']} backend, {proof['frontend_tests_passed']} component, "
                     f"{proof['e2e_tests']} end-to-end."],
        # Two different workloads, kept as two separate statements: this capture (n jobs) and the test's budget
        # (both numbers parsed from the test by proof.py perf).
        [86.7, 91.9, f"{source['planner_ms']} milliseconds for {n} jobs. "
                     f"Test budget: {proof['perf_budget_seconds']:g} seconds for {proof['perf_jobs']}."],
    ]


def script_md(cues: list[list], source: dict, proof: dict) -> str:
    rows = []
    for i, scene in enumerate(SCENES):
        # Scenes overlap by 0.4 s for the cross-fade; a cue belongs to the scene it starts in.
        end = SCENES[i + 1]["a"] if i + 1 < len(SCENES) else DURATION
        text = " ".join(t for a, _, t in cues if scene["a"] <= a < end)
        rows.append(f"| {int(scene['a']) // 60}:{int(scene['a']) % 60:02d} | {scene['name']} | {text} |")
    words = sum(len(t.split()) for _, _, t in cues)
    if source["demo_jobs"]:
        provenance = "The planner run is real; the jobs are the app's demo listings and the CV is a demo CV, not any real person's."
    else:
        provenance = "The planner run is real, over the account's own jobs and CV."
    jobs_line = (f"demo job listings from the app's own demo data, scored against {cv_phrase(source)} "
                 f"(experience and project text unchanged; a demo CV, not any real person's)"
                 if source["demo_jobs"] else "the author's own saved, applied and pasted jobs")
    return "\n".join([
        "# Skill Planner \"Transit Map\": 90-second video script",
        "",
        f"About {words} words. Generated by `video/skill-planner/build_data.py` from `video/data/skill_gaps.json`",
        f"(captured {source['captured_at']}) and `video/data/proof.json` ({proof['date']}, commit {proof['commit']}).",
        "Edit the builder, not this file. The captions in `SkillPlanner-Motion.mp4` use exactly this text and timing.",
        "",
        "**Regenerate** (Windows, from the repo root; see the 3-minute video's `NARRATION_SCRIPT.md` for the Piper setup):",
        "",
        "```",
        "backend\\venv\\Scripts\\python video\\skill-planner\\capture.py --email EMAIL   (add --demo-jobs if it says so)",
        "C:\\Python314\\python.exe video\\skill-planner\\proof.py backend   (then frontend, e2e, perf, git)",
        "C:\\Python314\\python.exe video\\skill-planner\\build_data.py",
        "cd video && tts\\Scripts\\python narrate.py data\\skill-planner-narration.wav --cues data\\cues.json --duration 92 --min-cues 12",
        "C:\\Python314\\python.exe render.py skill-planner.html data\\skill-planner-silent.mp4",
        "ffmpeg -i data\\skill-planner-silent.mp4 -i data\\skill-planner-narration.wav -map 0:v -map 1:a -c:v copy "
        "-af \"loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000\" -ac 2 -c:a aac -b:a 160k -shortest SkillPlanner-Motion.mp4",
        "```",
        "",
        "| Time | Scene | Narration |",
        "|---|---|---|",
        *rows,
        "",
        "## What's real on screen",
        "",
        f"- **Stations, counts, skill names, scores and the route:** one real `GET /api/skill-gaps` response, captured "
        f"{source['captured_at']}, over {jobs_line}. {provenance}",
        "- **In the app:** a Playwright screenshot of the running Skill Planner on the same data.",
        f"- **Test counts:** the runners' own output on {proof['date']} (commit {proof['commit']}); the {proof['perf_budget_seconds']:g} s budget for {proof['perf_jobs']} jobs is "
        f"`backend/tests/test_skill_gaps_perf.py`, which measured {proof['perf_seconds']} s.",
        "- **\"I have this\" scene:** illustrative only. It shows the existing flow; no skill was confirmed for the video.",
        "- **Map geometry:** where lines and stations sit is illustrative layout. Only the numbers, labels and band colours are data.",
        "",
    ])


def main() -> None:
    record = json.loads((DATA / "skill_gaps.json").read_text(encoding="utf-8"))
    proof = json.loads((DATA / "proof.json").read_text(encoding="utf-8"))
    for key in ("backend_tests_passed", "frontend_tests_passed", "e2e_tests", "perf_seconds", "perf_budget_seconds",
                "perf_jobs", "commit", "date"):
        assert key in proof, f"proof.json lacks {key}; run the matching proof.py part"
    resp = record["response"]
    source = {k: record[k] for k in ("captured_at", "source", "demo_jobs", "planner_ms")}
    # The trimmed demo CV is part of what the capture is: carry its description to the page.
    source["resume"] = record["resume"]
    cues = build_cues(resp, proof, {**source, "trimmed_skills": record["trimmed_skills"]})
    for (a, b, _), nxt in zip(cues, cues[1:] + [[DURATION, DURATION, ""]]):
        assert a < b <= nxt[0], f"cue {a}-{b} overlaps the next one"
    for a, b, text in cues:
        scene = [sc for sc in SCENES if sc["a"] <= a < sc["b"]][-1]
        assert b <= scene["b"], f"cue {a}-{b} runs past scene {scene['id']} ({scene['b']}): {text}"
    # The video presents these as gaps to learn: none may be a skill the capture trimmed off the CV.
    trimmed = {t.lower() for t in record["trimmed_skills"]}
    named = [resp["skills"][0]["skill"]] + [st["skill"] for st in resp["path"]]
    for skill in named:
        assert skill.lower() not in trimmed, f"narrated skill {skill} is one the capture trimmed"
    (DATA / "cues.json").write_text(json.dumps(cues, indent=1, ensure_ascii=False), encoding="utf-8")
    js = "".join(
        f"window.{name} = {json.dumps(value, ensure_ascii=False)};\n"
        for name, value in (("SKILL_GAPS", resp), ("PROOF", proof), ("SOURCE", source), ("SCENES", SCENES),
                            ("CUES", cues), ("DURATION", DURATION))
    )
    (DATA / "skill-planner-data.js").write_text(js, encoding="utf-8")
    (VIDEO / "SKILL_PLANNER_SCRIPT.md").write_text(
        script_md(cues, {**source, "trimmed_skills": record["trimmed_skills"]}, proof), encoding="utf-8")
    for a, b, text in cues:
        print(f"{a:5.1f}-{b:5.1f}  {text}")


if __name__ == "__main__":
    main()
