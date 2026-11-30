# Working with SDLC360 from a coding agent

A coding agent (Claude Code, Codex, ...) working in an assessed repository can take its findings one by one, fix
each, and have SDLC360 say whether the fix closed it. The agent never decides that itself: a new scan, compared with
the first run, does. SDLC360 writes nothing into the repository.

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

A run id is the run folder's name. An unknown run or a finding that is not open is a 404.

## What to tell the agent

Paste this into the agent's session in the assessed repository, with the path to SDLC360:

> SDLC360 assessed this repository; it is at `<path to SDLC360>`. Do not chase the score.
> Take the findings in the order `python <path>/sdlc.py handoff <run> --list` gives, one at a time. For each, get its
> prompt with `--check <id>` and follow its steps: check the finding against the code first, and if it does not hold,
> say why and change nothing. If it needs a decision by people (owners, process, architecture), say so and change
> nothing. Otherwise one real change, one commit, tests green. A finding is closed only when `--verify` lists it under
> Closed and nothing is under Regressed. Report each finding: closed, rejected as false (why) or left to people.
