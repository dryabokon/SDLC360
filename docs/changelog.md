# Changelog

## Unreleased

- **Claude Code efficiency counts the sessions started in a subfolder of the project.** Claude Code keeps them in a
  log folder of their own (`D:\a\b\sub` -> `D--a-b-sub`); such a log counts only if the `cwd` it records is inside the
  project, so a sibling folder with the same prefix does not. Before, the trend stopped at the last session run from
  the project's root.
- **`start.sh` takes `SDLC360_GIT_HOSTS` from `.env`** (only this key; the shell wins). Without it, Re-assess of an
  Azure DevOps project failed with "Not recognised" after a restart from a plain shell.
- **The working copy is judged on the files git would commit**: tracked ones still on disk plus new ones not ignored.
  A git-ignored file on disk no longer passes a check or resolves a link in a document, and a tracked file deleted on
  disk no longer counts, so a local run of a branch agrees with the cloud's run of it once pushed.
- **A project can be deleted** from the project list (Delete, then Delete? to confirm): every run of it goes.
- **Branches show how fresh they are**: Re-assess and the add box list the branches of a repository by URL newest
  first, each with the age and date of its last commit (a commits-only bare copy in the cache, refreshed on each
  look; names only from `ls-remote` if that fails). The main-branch choice names the branch it takes.
- **No local run reaches the app**: `scan --send`, `/api/upload` and `src/upload.py` are gone; runs sent earlier
  (the DTC folder run next to github.com/dryabokon/DTC) are no longer listed.

- **develop is the main branch whenever it exists**, for a local folder and for a repository by URL alike. A repository
  by URL used to be assessed at its host's default branch: the cloud scored control-center-backend at a stale main
  (12.8) while the folder on disk was scored at develop (69.7).

- **A deployment can carry its organisation's mark**: `SDLC360_BRAND=<file.html>` for `deploy/gcp/site.sh` puts it at
  the left of the header. The file stays outside this repository (`src/brand.html` is git-ignored).

- **Azure DevOps repositories by URL**, hosted and local (`SDLC360_GIT_HOSTS=dev.azure.com`). The clone used to fail
  with TF401019: Azure DevOps refuses a `.git` suffix, now left out for `…/_git/<repo>`; its `<org>@` clone URL is
  accepted. Re-assess offers the branches of any repository given by URL (`/api/remote-branches`), not only of a
  local folder; the default branch is preselected.

- **Guide is a page of the app**, like Criteria: tabs For you, For the agent (steps, rules, every request, how to
  report a wrong finding), Architecture (a diagram only), and **Back to assessment**. A browser opening `/guide` goes
  to it (`/#guide`); an agent's `curl -s /guide` gets the text of the first two tabs alone (8 KB, no styles, no
  diagram). The line to tell Claude Code now says how to read it: `First read its guide with: curl -s .../guide`.

- **Re-assess next to the project name**, with a list of what it reads. A local folder: by default the folder as it is
  on disk (`sdlc360/improvements · on disk, 1 uncommitted`), or its main branch or another branch from the list (read
  from a throw-away clone; the folder is never switched). A repository by URL: its main branch. The two buttons in the
  project list (Re-assess, Re-assess working copy) are gone; each project there says which branch its last run read.
  The Assess form also offers the folder as it is on disk first. The CLI keeps the main branch as its default.
- **`/api/findings?repo=..&branch=..`**: the newest run of the agent's branch, not whichever run a person made last;
  `note` when that branch has no run. It returns `branch` as git names it (`main`, not `origin/main`), `on_disk` and
  `uncommitted`.

- **Guide: one page for you and your coding agent** (`/guide`, **Guide** in the header). Plain HTML without script,
  so a browser and `curl` read the same text: what SDLC360 is, what to tell Claude Code in your project ("SDLC 360 runs
  at ...; read .../guide first, then ..."), the rules for the agent and the read-only requests it can make (projects
  and runs, open findings in order, one finding in full, the whole run, the checklist, two runs compared). The agent
  only reads: the finding's prompt no longer tells it to run a scan; it works on a branch, leaves decisions about people
  and process to you, and you re-assess. `/api/findings` lists a run's open findings in order.
  `/api/findings?repo=<folder or URL>` finds the newest run of the agent's own repository (Windows, Git Bash and URL
  forms match) and says which commit and branch were assessed, so the agent can compare with its HEAD. The guide spells
  out the agent's steps and how you re-assess the working copy (Re-assess reads the main branch).
- **Two runs compared** (`python sdlc.py handoff <before> --verify <after>`, `/api/verify`): every finding as regressed,
  closed, improved, changed or still open; exit 1 on a regression. A closed check says what SDLC360 cannot see, so you
  can tell a real change from a file that only matches, and a warning says when SDLC360 itself changed between the
  runs. To see a change before it is committed to main, assess the folder with `--ref working-copy`.
- **Two scans in one second no longer share a run folder** (the second wrote over the first): the later one takes the
  next free second.

- **One checklist, no profiles.** The standard list is the only one. The profile picker, Save, Save as new, Delete,
  Apply to open run, the `--profile` flags and the `/api/profiles` routes are gone. The Criteria page is read-only.
- **Quotes and secrets.** The secrets check reports a generic secret by its length only, never its first characters.
- **No grade letter and no critical-gate sentence** in the headers; the score stays.
- **Azure pipelines in a folder, and the templates they include, are read.** Before, only files named
  `azure-pipelines*` were read. In Control Center and FireFly the tests, Gitleaks and the vulnerable-package check run
  in `.azure/pipelines/templates/*.yml`, so they looked absent. Now every YAML under `.azure/pipelines/`,
  `.azure-pipelines/` and `.azuredevops/pipelines/` is read, and so is each `template:` it includes. The Azure test tasks
  (`DotNetCoreCLI@2` with `command: test`, `VSTest@2`), `cargo deny` and `dotnet list package --vulnerable` are
  recognised. `ai.ci_agents` reads every CI, not only GitHub's, and counts an AI review job and `claude -p`.
  This was found by the blind cross-check of 2026-11-27. It moved 8 verdicts on 4 Fly repos (test.ci, sec.ci_scanning,
  ai.ci_agents), all to Met.
- **A feature spec is not the architecture document.** Dated specs and plans (`docs/superpowers/specs/2026-09-03-...-design.md`,
  `docs/plans/`) were accepted as the architecture document in three Fly repos, and its freshness was measured on them.
  `documentation/` is now searched like `docs/`, which finds control-center-backend's real
  `documentation/architecture/overview.md`. 5 verdicts moved: arch.doc and arch.fresh to Not met in firefly-runtime and
  control-center-app, and arch.fresh to Met in control-center-backend.

- **A local folder is assessed at its main branch, not at what is checked out.** That is the most recently updated of
  origin/HEAD, main, master and develop, as last fetched. It is read from a throw-away shared clone, and nothing is
  fetched or written. `--ref <branch>` or `--ref working-copy` picks another. The app's scan form lists the branches,
  and the report header names the branch and warns when the folder last fetched over 7 days ago. Before, Fly2 was
  judged at a two-month-old feature branch, and origin/HEAD pointed control-center-backend at a main from March while
  the work is on develop.
- **Credential files are judged by what they hold.** A committed `.env` of flight parameters or a port is
  configuration (Met, listed). A real password, token or private key fails, and the evidence names the keys, never
  the values. Before, any `.env` failed by name.
- **Steps for Azure DevOps.** Recommendations name branch policies, build validation,
  `.azuredevops/pull_request_template.md` and the automatically included reviewers, when the remote is on
  dev.azure.com. They no longer send people to GitHub's settings. `--forge` overrides the remote. An Azure PR template
  alone meets `hyg.templates`.
- **Hand a finding to a coding agent** (`python sdlc.py handoff <run> [--list | --check <id>]`, and **Copy prompt
  for an agent** under What to do in the app): a prompt built from the run alone with Expected, Found and What to do,
  for the agent working in the assessed repository. It checks the finding against the code first, makes one change in one
  commit and names the scan that re-checks it. Broken or behind skills come first. A skill broken by failing
  calls now says so in What to do (it said "files that are gone").
- **Three wrong verdicts fixed on Azure DevOps projects** (found on fly2-integration-tests and its neighbours):
  `rev.via_pr` now counts Azure's `Merged PR 123:` merges (control-center-backend: 88 of 100, was 0);
  `test.framework` accepts `unittest.TestCase` suites; an Azure pipeline under any name
  (`azure-pipelines-flight-smoke.yml`) counts as another CI and is read for test and security steps.
- **One remote: GitHub.** GitLab is no longer used for SDLC360 itself: `.gitlab-ci.yml` is gone (`.github/workflows`
  runs the same gates), AGENTS.md and `.env.example` name `origin` (github.com/dryabokon/sdlc360) only. Assessing
  repositories on GitLab is unchanged.
- **Skill verdicts are kept in `report.json`** (they were `null`), and plain notes `.agents/skills/<name>.md` are judged
  like skills: reading one in a Claude Code session is a use.
- **Claude Code efficiency in five areas**: Gather context, Take action, Verify work, Commit and Capture, each with the
  practice from Anthropic's Claude Code best practices and what is in place. The checks and the score are unchanged;
  related checks of other aspects are linked for reference and scored where they are.
- **Fixed: a refreshed repository was assessed at an old branch.** `git fetch origin` + `checkout FETCH_HEAD` on a
  detached cached clone took the first branch by name, not the default one (rich was assessed at a 2022 release
  branch, httpx and smolagents at 2025 ones). A refresh now fetches the remote's default branch (`refresh_clone`).
- **Seven wrong verdicts fixed**, found by a blind review of a client data-migration repository against its code:
  a link into a dot folder (`.cursor/mcp.json`) counted as broken (`doc.links`, `sk.links`, `ai.instructions_fresh`);
  a generated `design.md` deep in the tree counted as the architecture document (`arch.doc`, `arch.fresh`); the word
  "build" in a sentence counted as a build command (`ai.instructions_quality`); agent hooks that only count tokens
  counted as guardrails (`ai.guardrails`); a linter skill's own `ruff.toml` counted as the project's linter
  (`hyg.lint`, `hyg.format`); integration tests named by what they check (`post_build/`, `reconcile.py`) were not
  seen (`test.layers`); a package's `docs/` folder was not counted (`doc.docs_dir`). Regression tests in
  `tests/unit/test_heuristics.py`; on the reference set only pydantic-ai changed (two link checks now Met).
- **Fixed** `ai.instructions`: `.claude/CLAUDE.md` is a root instruction file (Claude Code reads it as the project file);
  it was Partially met and its quality and freshness were not judged.
- **What to do, the same for every check.** Every check names its habit in plain words (`**The habit.**` in the
  acceptance criteria, `HABITS` for Claude Code efficiency); What to do starts with it, in plain text, and a met check ends
  with a green "✓ Done". An open one gives the step for this project with how many are left and of what (the missing
  sections, files and links named) and up to five items. A check that needs another first says so and links it (CI before its stages, the
  instruction file before its quality). Nine checks that had no step now have one.
- **GitLab projects** get GitLab steps (merge requests, `.gitlab-ci.yml`, Renovate, `.gitlab/` templates, CODEOWNERS
  approval), from the repository URL or the remotes of a working copy. `.gitlab-ci.yml` is read for test and security
  steps and GitLab's SAST / Secret Detection templates count. The GitHub Actions checks are Not applicable when another
  CI runs instead of failing (they cannot read it yet), and GitLab merge request and issue templates count.
- **Fixed** `ai.scoped_context`: Claude Code rules in `.claude/rules/` with a `paths:` filter, the way its acceptance
  text quotes, now count as scoped context; a rule without `paths:` loads always and does not.
- **Where the money went**, as three checks first in the Claude Code efficiency aspect (`agent.cost_in_work`,
  `agent.cost_reread`, `agent.cost_no_commit`): the cost at API prices split three ways, each dollar once (work in
  commits, re-reading long conversations, sessions without a commit), each with Expected, Found and What to do; the
  biggest loss is also in the aspect's head line. Timeline totals. Computed in `agent_usage.money`.

- **GitLab CI** with the gates of `ci.yml`.
- **Hosted** on Cloud Run behind Google sign-in (`deploy/gcp/site.sh`, `docs/deploy-gcp.md`): repository URLs
  only, GitHub and the hosts in `SDLC360_GIT_HOSTS`; assessments shared in a Cloud Storage bucket. `site.sh seed` fills
  the project list with the reference set and `SDLC360_SEED`.
- The header reads just "SDLC 360°: AI-readiness of a project repo".
- **Claude Code efficiency for any repository assessed by URL**, hosted too: pick the project's folder under
  `.claude/projects` in the browser; it sends only numbers (no prompts, no code). Seeded examples show it with
  their authors' sessions (`site.sh sessions`, `python sdlc.py attach-sessions`).

- **Agent use** tab (prototype) for local projects, laid out like an aspect: seven rules about how the coding agent
  works (attributed, sessions end in a commit, small commits, tests, little friction, lean context, skills used),
  judged from Claude Code session logs and git history; Found names the real sessions and commits.
- The app receives Claude Code telemetry (OTLP/JSON on `/v1/metrics`, `/v1/logs`) into `.cache/telemetry/`.

- **Calibration** in the Overview of the **Criteria** page (or `python sdlc.py calibrate`): the reference set
  with the reason each repository is in it, your own repositories added to it, and **Run calibration**. A calibration
  assesses each repository at its latest commit with the Standard criteria and saves a snapshot of every verdict in
  `runs/calibrations/<id>.json`. The result says what was assessed, by which scanner commit, what was recorded, how
  each check split across the set, and which verdicts changed since the previous calibration: on the same commit (the
  scanner changed them) or on a newer one (the project did).
- The calibration result is one matrix: every check on every reference repository, with overall and per-aspect scores
  on top. The **Criteria** page shows for each capability how it did on the reference set (column **Ref. set** and a
  block in the details), so you can decide whether to keep, relax or switch it off. A rule in the matrix opens it in
  its aspect.
- The **Projects** button is gone: the project name in the second row is the selector.
- Reference repositories are pinned to commits (`assessment/calibration/pins.json`): calibrations differ only where
  the rules changed. **Move to latest commits** / `calibrate --latest` moves the pins on purpose.
- Calibration runs are no longer listed under the projects; they open from the matrix.
- The Criteria page shows **Ref. set** as `met/assessed`, marked `*` when the profile's numbers differ from the
  standard ones the calibration used. The text under a rule states facts and does not advise switching a rare rule off.
- **Apply to open run** and **Delete** moved to the profile bar.

- New header: a black brand bar with the SDLC 360° mark, **Projects** and **Criteria** buttons and the theme switch
  on the right; below it, the open project with its source, commit, date and criteria. The Assessment / Capabilities
  tabs are gone: the assessment is the main view, and the settings are the **Criteria** page (`#criteria`;
  `#capabilities` still works).

- **Nine aspects of equal weight**: Docs & Architecture (merged), AI Harness, Skills, **Code Review** (new), Tests,
  Code Quality, CI/CD (now with one-command setup and pinned toolchains), Security & Secrets (now with the lockfile),
  LLM Usage & Cost. Architecture and Reproducibility are no longer aspects of their own.
- A check's aspect is its section in `assessment/capabilities.md`, not the module of its rule; older runs are
  regrouped the same way when opened.
- New checks: changes reach main through pull requests, changes are small (median files per change), an AI usage
  policy is written down, agent-written commits are attributed. CODEOWNERS and PR templates moved to Code Review.
- Removed: cloud cost controls, CI-minute cost (a duplicate of CI speed), provenance of results and seeded randomness
  (ML-specific; candidates for an ML profile).

- A capability's details are shorter: **How we check** (with "Not seen:" for blind spots and known flaws) and
  **Why it matters**. "Partially met" is explained in the verdict, only when it applies.
- A quote links to our own reference card (publisher, date, licence, retrieval date, the copy we keep and its
  SHA-256, key points) instead of the publisher's page, which may move. Reports embed the cards they cite.
- The overview shows the radar and the aspect scores only ("Where to start" and "What is going well" are gone).
- An open capability reads as three rows, **Expected**, **Found** and **What to do**, styled like the folded details. Criticality, status and
  percentage are shown only in the list on the left. **Accepted when** moved into the folded details. The detail
  panel is wider.
- Older runs list their aspects in the current order and under the current names, like the Criteria page. Their
  "Runs & Reproducibility" aspect (before 0.4) is shown as today's Reproducibility, its `run.*` checks as `rep.*`.
- `start.sh` / `stop.sh` work from WSL when the server runs on the Windows interpreter, and print the address at once.

## 0.5.0 (2026-11-06)

- Two tabs: **Assessment** and **Capabilities**, with the same layout. Recommendations, Dynamics and How it works are
  gone for now.
- Recommendations live in the Assessment: the overview says where to start and what is going well; an open
  capability shows what to do right in its row and its card, a met one gets a short acknowledgement.
- Every capability has one plain **Accepted when** sentence; its numbers are the thresholds and are edited inline in
  the Capabilities tab. The technical details are folded away.
- Thresholds now are the acceptance numbers themselves (`min_words` 340 instead of a "target" of 400), so the
  sentence and the verdict agree exactly.
- Scans from the app and `scan` without `--history` no longer re-score past commits.
- Open runs are re-judged in memory when loaded, so they show the current texts.

## 0.4.0 (2026-11-06)

- **Capabilities** instead of "expectations": the catalog is `assessment/capabilities.md`.
- **Profiles**, edited in the new **Capabilities** tab: switch capabilities off, change priorities, set thresholds,
  add your own capabilities with "met when" in plain words. Saved as `assessment/profiles/<name>.json`; *Standard* is
  the read-only baseline, *Prototype* a relaxed example. **Apply to this run** re-judges the open run at once.
- Thresholds of twelve rules (README length, docs pages, docstring share, test files, test ratio, file size, root
  files, diagrams, decision records, freshness of docs and architecture, size for boundary tooling) are parameters.
  The acceptance texts quote the numbers in force. A changed threshold is flagged until the project is re-assessed.
- `scan --profile`, `render --profile`; the manifest records the profile and the `reproduce` command includes it.
- `review.json` uses the key `capabilities` (`expectations` is still read).

## 0.3.0 (2026-11-06)

- Everything a person edits is in one folder, `assessment/`, with a guide: `expectations.md` (was
  `checklists/default.md`), `acceptance-criteria/` with one file per aspect (was one 790-line
  `checklists/acceptance.md`) and `references/` (was `docs/sources/`).
- Acceptance criteria are easier to read and edit: plain paragraphs and bullets, quotes as markdown quotes, and
  references named by their folder (`nist-ssdf`) instead of `S09`. A test keeps headings equal to the expectations.
- Fewer files in the root: `CONTRIBUTING.md` and `SECURITY.md` moved to `.github/`, `CLAUDE.md` to `.claude/`,
  the changelog to `docs/changelog.md`. `docs/adr/` became `docs/design-decisions/`, `docs/review.md` became
  `docs/reviewer-verdicts.md`.
- `doc.standard_files` also accepts a changelog in `docs/`.
- CI now runs on changes to `assessment/*.md` (they were skipped as documentation).

## 0.2.0 (2026-11-06)

- Every expectation is justified: `checklists/acceptance.md` says how it is judged (met / partially / not met,
  limits, known gaps) and quotes published guidance verbatim, or says it is our convention. 13 sources in
  `docs/sources/` with licences, dates and checksums.
- Runs & Reproducibility became **Reproducibility**: no expectation about a `runs/` folder any more; lockfiles,
  pinned toolchains, entry points, documented reproduction, provenance and seeds instead. pydantic-ai: 86.9 → 91.1.
- Aspects ordered as a project is built: architecture, docs, harness, skills, hygiene, tests, security,
  reproducibility, CI/CD, cost.
- New top-level tab **How it works**: components, the user journey, where to change what, scoring rules, sources.
- The detail panel shows "Partially met when", "Limits", "Known gap" and "Basis".
- README rewritten for readers who are not engineers; technical reference moved to `docs/usage.md`.
- Fixes: one workflow satisfies `ci.present`; every YAML form of the `pull_request` trigger counts;
  `CLAUDE.local.md` no longer counts as project instructions.

## 0.1.0 (2026-11-06)

- Ten-aspect scanner with a markdown checklist of expectations, three priorities and a critical gate.
- Run folders with manifest, report, HTML dashboard and log. `render` re-applies the checklist and review without re-scanning.
- Web app (`start.sh` / `stop.sh`): project picker, folder picker, scan jobs, Assessment / Recommendations / Dynamics.
- Dynamics: weekly velocity and re-scored past commits.
- Local server accepts only local `Host` / `Origin`. A failed scan leaves a `status: failed` manifest.
- Tests (unit + integration on real fixture repos), CI on Linux and Windows, pre-commit, design decision records.
