---
name: scan-repo
description: Run an SDLC360 assessment of a GitHub or local repository and summarise the result. Use when the user asks to assess, scan, score or audit a repository, or wants to know what a project lacks.
---

# Scan a repository

1. Resolve the target: a GitHub URL, `owner/repo`, or an absolute local path that is a git repository.
2. Run the scan. A quick scan without history takes seconds. A full scan re-scores 8 past commits and takes up to
   a few minutes on large repositories:

   ```bash
   python sdlc.py scan <target> --no-history     # quick
   python sdlc.py scan <target> --history 8      # also re-score 8 past commits (slower)
   ```

   The last line of output is the run folder `runs/<id>/`.
3. Read `runs/<id>/report.json` and do not scrape the HTML:
   - `overall.score`, `overall.grade`
   - `dimensions[]`: `score`, `capped_by` (critical gate), `checks[]` with `status`, `priority`, `evidence`, `recommendation`
   - `top_actions[]`: ranked fixes
4. Report back in this order: the overall result; the aspects capped by the critical gate and why; the 5 most
   valuable actions with their evidence. Quote evidence from `checks[].evidence` and do not invent it.
5. Point the user to `runs/<id>/report.html`, or to `./start.sh` for the web app.
6. In another repository the person tells its agent the line
   "SDLC 360 runs at http://127.0.0.1:8360. First read its guide with: curl -s http://127.0.0.1:8360/guide Then:
   assess this repository" (or "fix the most important finding", the first of its findings, or "fix <finding>"). That agent downloads the scanner from the app (`/sdlc.pyz`;
   behind the hosted app's Google sign-in it goes through the person's browser) and assesses its own folder for
   itself: `python sdlc.pyz scan . --ref working-copy`, `handoff <run> --list | --check <id> | --verify <later run>`.
   It sends nothing back. The app shows only what is pushed, assessed by the app itself from the repository: after
   the push the person presses Re-assess on that branch. Never `--send` a local run to the hosted app: a draft of
   one machine is not what the team should see (decided 2026-12-01).

If the scan fails, read `runs/<id>/scan.log` and `manifest.json` (`status: failed`, `error`).
