# Working with SDLC360 from a coding agent

A coding agent (Claude Code, Codex, ...) working in an assessed repository can take its findings one by one, fix
each, and have SDLC360 say whether the fix closed it. The agent never decides that itself: a new scan, compared with
the first run, does. SDLC360 writes nothing into the repository.

## Start: one page for the person and the agent

In the app, open the run and the **Fix with an agent** tab. It gives one line to send to Claude Code, opened in the
repository's folder:

> Read http://127.0.0.1:8360/agent/&lt;run&gt; and follow it.

`/agent/<run>` is one address with two faces. A browser is sent to the app's Fix with an agent view: how to start, the
progress and the findings in order. The progress is the newest re-check against this run, grouped as below. A re-check
is a later run of the repository at its working copy, or at a branch or commit other than this run's. A re-assessment of
the main branch or a calibration pinned at the same commit is not one: what it closed was not the agent's work. When
SDLC360 itself changed between the two runs (the commit in their `manifest.json`), the view and `--verify` say so: a
verdict may have moved because of the scanner. The address is cleared once the run is open, so the project dropdown
and a reload work as usual, and another project opens at its overview. Anything
else (`curl`, an agent's fetch) gets the brief as markdown: the rules, the steps for each finding with every command
spelled out, and the findings in order. `/agent/<run>?as=text` shows the text in a browser. `/agent/<run>/<finding>` is
that finding's prompt as text. The brief tells an agent whose fetch tool summarises pages to read it with `curl`.

The rest of this page is what the brief does, step by step, for running it by hand.

## The loop

1. **Assess once.** `python sdlc.py scan <folder>` prints the run folder (the "before" run).
2. **Findings in order.** `python sdlc.py handoff <run> --list`: broken or behind skills, the ranked actions, idle skills.
3. **One prompt per finding.** `python sdlc.py handoff <run> --check <id>`. It carries Expected, Found, What to do,
   what SDLC360 looks at and cannot see, and the steps below.
4. **The agent** checks the finding against the code (it may be a false positive: then it stops and says why), makes
   the smallest real change, one commit, and runs the tests.
5. **Re-check.** `python sdlc.py scan <folder> --ref working-copy --no-history` (a remote repository: `--ref <branch>`
   after pushing). A plain scan of a local folder reads its main branch and would not see the change.
6. **Verdict of record.** `python sdlc.py handoff <before> --verify <after>`. Exit code 1 on a regression or when the
   two runs are of different sources.

`--verify` sorts every finding of the before run:

| Group | Meaning |
|---|---|
| Regressed | met before, open now. Listed first |
| Closed | open before, met now. A closed check also says what SDLC360 cannot see: a person checks the change is more than a file that matches |
| Improved | not met before, partially met now |
| Changed, a person looks | open before, now neither met nor open (no longer applies, awaiting review) |
| Still open | open before and now |

Skills count the same way: broken, behind or idle before, `current` now is Closed.

## HTTP (the local app, http://127.0.0.1:8360/)

| Call | Returns |
|---|---|
| `POST /api/scan` `{"target": "<folder>", "ref": "working-copy", "history": 0}` | `{"job": "<id>"}` |
| `GET /api/jobs/<id>` | `status` (`queued`, `running`, `done`, `error`) and `run_id` when done |
| `GET /api/findings?run=<run>` | `{"run", "findings": [{id, kind, title, status}]}` in the order to fix them |
| `GET /api/handoff?run=<run>&id=<finding>` | `{"prompt"}`: the text of step 3 |
| `GET /api/verify?before=<run>&after=<run>` | the groups above as JSON: `regressed`, `closed`, `improved`, `changed`, `still_open`, `same_source` |
| `GET /api/brief?run=<run>` | what the Fix with an agent view shows: findings (with their aspect), the commands, `rechecks` and `progress` |
| `GET /agent/<run>` | the brief: a browser is redirected to the app, anything else gets markdown |
| `GET /agent/<run>/<finding>` | that finding's prompt as text |

A run id is the run folder's name. An unknown run or a finding that is not open is a 404.

## Without the app

The one line above is all an agent needs. Without the app running, paste this instead, with the path to SDLC360:

> SDLC360 assessed this repository; it is at `<path to SDLC360>`. Do not chase the score.
> Take the findings in the order `python <path>/sdlc.py handoff <run> --list` gives, one at a time. For each, get its
> prompt with `--check <id>` and follow its steps: check the finding against the code first, and if it does not hold,
> say why and change nothing. If it needs a decision by people (owners, process, architecture), say so and change
> nothing. Otherwise one real change, one commit, tests green. A finding is closed only when `--verify` lists it under
> Closed and nothing is under Regressed. Report each finding: closed, rejected as false (why) or left to people.
