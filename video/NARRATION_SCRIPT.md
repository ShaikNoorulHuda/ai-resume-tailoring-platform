# Career Intel Platform: 3-minute video script

About 400 words at a relaxed 130–140 words per minute. The captions in
`Career-Intel-3min.mp4` use exactly this text and timing, so a recording
that follows the timestamps will line up with the animation.

**Voiced version:** `Career-Intel-3min-voiced.mp4` uses a local neural voice
(Piper, `en_GB-cori-high`; nothing is sent to an online service). To regenerate it:

```
python -m venv tts && tts\Scripts\pip install piper-tts numpy
cd video && ..\tts\Scripts\python -m piper.download_voices en_GB-cori-high
..\tts\Scripts\python narrate.py narration.wav
ffmpeg -i ..\Career-Intel-3min.mp4 -i narration.wav -map 0:v -map 1:a -c:v copy -af "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000" -ac 2 -c:a aac -b:a 160k -shortest ..\Career-Intel-3min-voiced.mp4
```

**To use your own voice instead:** record it as `voice.wav` (or `.m4a`), then run:

```
ffmpeg -i Career-Intel-3min.mp4 -i voice.wav -c:v copy -c:a aac -b:a 160k -shortest Career-Intel-3min-voiced.mp4
```

| Time | Scene | Narration |
|---|---|---|
| 0:00 | The problem | Most CV tailoring tools do one thing: copy the job description into your CV. It gets you past the keyword filter, then falls apart in the first technical interview. Career Intel Platform takes the opposite approach. |
| 0:16 | What it does | Upload your CV, paste a job description, and it shows how well you match, fixes what an applicant tracking system would flag, and tailors your CV to the job, without inventing a single skill, number or employer. |
| 0:32 | Pipeline | Seven steps run the same way for pasted, searched and spreadsheet-imported jobs. Parse the CV, analyse the job, score the match, check ATS formatting, rewrite each role with a language model, verify every rewrite, and render a two-page PDF. |
| 0:52 | Job keywords | Job descriptions bury their requirements in long sentences. The platform reduces them to the short keywords recruiter software actually scans for, and ignores filler like "closely" or "hiring". For this G-Research role it finds 26 real keywords, and reports honestly that the CV covers 4. |
| 1:16 | "I have this" | Missing keywords are never pasted in. If you genuinely have one, you confirm where you used it: which job, which project. Only then does tailoring use it, in that role and in a Key Skills section written in the job's own words. |
| 1:36 | Evidence checks | Every sentence the model writes passes a deterministic checker before you see it. It rejects numbers you never stated, job terms your CV never mentions, a technology moved into a job that never used it, and keywords bolted onto unrelated work. A rejected sentence falls back to your own words. |
| 2:04 | The PDF | The result is a clean, two-page, ATS-friendly PDF: summary, key skills, experience, projects and skills, set to fill both pages and never cut. |
| 2:20 | Platform | Around it: job search with server-side filters, Excel import with de-duplication, and export with match results. Built with Next.js, FastAPI and SQLAlchemy, running on Anthropic, a local Ollama model, or an offline demo provider. |
| 2:40 | Proof | 858 backend tests, 16 end-to-end browser tests, 307 commits. Career Intel Platform: tailored CVs you can defend in the interview. |

## What's real on screen

- **Keyword scene:** the G-Research job description, its 26 extracted keywords and the 4-of-26 result come from a real run of the platform on the author's CV (27 Sep 2026).
- **Evidence scene:** the three rejected sentences are real model output from test runs on the author's CV, shown with the original wording that was kept.
- **PDF scene:** the pages are the actual tailored PDF from that run.
- **"I have this" scene:** illustrative only. It shows the flow; the author has not confirmed that keyword.
- **Test and commit counts:** from the repository on 27 Sep 2026.
