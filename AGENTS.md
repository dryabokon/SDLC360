# Agent instructions

Rules for any coding agent (Claude Code, Codex, ...) working in this repository. Keep this file short and current:
point to the docs instead of copying them, and fix a rule here the moment it goes stale. Task-shaped know-how lives
in `.claude/skills/<name>/SKILL.md`.

## What this is

SDLC360 scans a git repository (GitHub, another git host or local) and assesses nine aspects of its engineering maturity against a
markdown checklist of capabilities. Output: a run folder in `runs/` with `report.html`. Stdlib-only Python 3.12.
Read `README.md` first, then `docs/architecture.md`.

## Commands

- run the app: `./start.sh` / `./stop.sh` (http://127.0.0.1:8360/)
- hosted: `bash deploy/gcp/site.sh [deploy|remove]` (Cloud Run + IAP, `docs/deploy-gcp.md`)
- git: one remote, `origin` = github.com/dryabokon/sdlc360 (GitHub; GitLab is no longer used). The same repository is
  worked on from more than one machine: `git pull` before you start, push to `origin`. Plain `git push origin <branch>`
  with git's credentials, or the git-hosting skill with `GH_TOKEN` in `.env` (see `.env.example`):
  `python .claude/skills/git-hosting/scripts/githost.py git push origin <branch>`. The `gcp` skill shows and checks the hosted service.
- scan: `python sdlc.py scan <url|owner/repo|path> [--no-history] [--ref <branch>|working-copy] [--forge github|gitlab|azure]`;
  the CLI assesses a local folder, and a repository by URL, at its main branch (develop if there is one, else the newest of origin/HEAD, main, master) from a
  throw-away shared clone; the app's Re-assess (next to the project name) defaults to the folder as it is on disk
  (`working-copy`: the files git would commit, tracked or new and not ignored), its list picks main or another branch. `/api/findings?repo=&branch=` gives an agent its branch's run
- the scanner in one file: the app serves `/sdlc.pyz` (`src/pack.py`, built from this checkout); on a person's machine
  `python sdlc.pyz scan . --ref working-copy` and `handoff` assess there, for that person's agent only. The hosted app
  shows only what is pushed, assessed by itself from the repository (Re-assess); there is no way to send it a local run
  (no `--send`, no `/api/upload`; runs sent earlier carry `uploaded_at` and are not listed)
- the project list: Delete removes every run of a project (`POST /api/projects/remove`); the branches of a repository by
  URL come with the date of their last commit, newest first, from a commits-only bare copy (`cache/branches/`)
- hand a finding to an agent in the assessed repository: `python sdlc.py handoff <run-id> [--list | --check <id> | --verify <later-run>]` (`src/handoff.py`); what an agent in another repository can ask the app: `src/guide.html` at `/guide`
- calibrate: `python sdlc.py calibrate [--latest]` (the app's refresh button is `--latest`: moves the pins; writes `runs/calibrations/<id>.json`)
- tests: `.venv/Scripts/python -m pytest --cov` (Linux/macOS: `.venv/bin/...`)
- lint, format, types: `.venv/Scripts/ruff check .`, `.venv/Scripts/ruff format .`, `.venv/Scripts/mypy`
- setup: `python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt && .venv/Scripts/pre-commit install`

## Layout

- `sdlc.py`: CLI entry point; `src/cli.py` defines the commands.
- `assessment/`: defines the assessment, see `assessment/README.md`. `capabilities.md` (catalog, standard priority),
  `profiles/<name>.json` (overrides edited on the Criteria page; `standard` is read-only),
  `acceptance-criteria/<NN-aspect>.md` (how each one is judged, quotes), `references/<name>/` (published basis),
  `calibration/reference-set.json` (default reference repositories, read-only), `calibration/custom.json` (added in the app)
  and `calibration/pins.json` (the commit each one is assessed at).
- `src/profiles.py`: profiles and `PARAMS`, the thresholds a profile may change. A rule reads them with
  `repo.param(check_id, key)`, never a literal; its acceptance text quotes them as `{key}`.
- `src/dimensions/<rules>.py`: scanner rules, grouped by topic. The aspect a check belongs to is its section in
  `assessment/capabilities.md`, not its module (`src/dimensions/__init__.py` lists the aspects). A check id
  (`sec.no_secrets`) must have a block in `assessment/acceptance-criteria/` and usually a line in the catalog.
  Quotes must be verbatim from `assessment/references/`.
- `src/scanner.py`: `scan()` produces raw `auto_checks`; `finalize()` applies checklist, review and the critical gate.
  `finalize()` must stay idempotent: re-rendering a run never re-scans.
- `src/agent_usage.py`: the Claude Code efficiency and Timeline tabs (prototype): Claude Code session logs (`~/.claude/projects/`, read only)
  joined with `git log`, judged by rules shaped like scanner checks. `serve.py` also keeps Claude Code
  telemetry posted to `/v1/*` in `.cache/telemetry/`. Hosted, the numbers of sessions come from the browser
  (`parseSession` in the template must stay equal to `parse_session`: `tests/unit/test_agent_upload.py`) or from
  `sdlc.py attach-sessions`, and are kept in the run (`agent_sessions.json`). They stay with the project: a new run
  takes the sessions of the previous one (`carry`, from `run_scan`), and sessions sent again are added by id, never
  put in place of the kept ones (`attach`): Claude Code deletes old logs. Never keep text from a log.
- `src/skill_review.py`: one verdict per project skill (broken, behind, idle, up to date, procedure) from the files it names and
  their git history, refined by session numbers (`skills`, `skill_errors` of `parse_session`). Verdicts, not scores.
- `src/runner.py`: one scan = one run folder; `src/serve.py`: local web app; `src/template.html`: the whole UI.
- `src/hosting.py`: hosted mode (`SDLC360_CLOUD=1`) and git hosts besides GitHub. Anything that reads the server's own
  disk or logs must stay off when hosted (`serve.LOCAL_ONLY`, `check_target`).
- `tests/unit`, `tests/integration`: the integration fixtures are real throw-away git repos (`tests/conftest.py`).

## Conventions

- You must not add runtime dependencies: stdlib only (`docs/design-decisions/01-standard-library-only.md`). Dev tools go in
  `requirements-dev.txt`, pinned with `==`.
- You must never write into a scanned local repository: read files in place, use `git clone --shared` for history.
- A run holds verdicts, paths and numbers, never text of the assessed repository: no line of a file, no commit
  message (`tests/integration/test_no_repo_text.py`). The run is what may leave the user's machine.
- A changed heuristic needs a test. A fixed false positive gets a regression test in `tests/unit/test_heuristics.py`.
- Thresholds, scores and ranking are computed in Python. The template only renders them.
- Scores are shown as verdicts with evidence. Do not add fractional weights to checks that are not in the checklist.
- Commit without `-q` and end the message with the `Co-Authored-By` trailer: the Claude Code efficiency tab links sessions to
  commits by them. One finished task, one commit.
- Never commit `.env`, `runs/*` or `.cache/`. Test secrets are assembled at runtime (`"AKIA" + "..."`).
- Before finishing: ruff, mypy and pytest are green; README / docs / this file are updated if behaviour changed.
