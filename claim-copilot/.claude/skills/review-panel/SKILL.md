---
name: review-panel
description: Send a change to a four-reviewer panel at once (security-hat, design-hat, blackbox-hat, code-reviewer) and write docs/reviews/review-<date>.md with what each found, who found what, where they disagree, and a triage table. By default it reviews every uncommitted change; arguments narrow it to a kind of change, some paths, the staged changes, or everything since a revision. Every run also checks which tracked files should probably be ignored. Reports only; it fixes nothing. Only the user can run it.
disable-model-invocation: true
argument-hint: "[--kind code|tests|docs|prompts|tooling|data]... [paths...] [--staged | --since REV] [--blackbox | --no-blackbox]"
allowed-tools: Agent, Read, Grep, Glob, Write, Bash(git status:*), Bash(git diff:*), Bash(git ls-files:*), Bash(git check-ignore:*), Bash(git rev-parse:*), Bash(git log:*), Bash(date:*), Bash(mkdir:*), Bash(ls:*), Bash(grep:*), Bash(awk:*)
---

# review-panel

You are the **chair** of a review panel. You gather the change, send it to four independent reviewers **in parallel**, then write one report that shows what each found, where they agree and disagree, and what should happen to every finding.

Run from the repository root (`claim-copilot/`). Do not read, print or commit `.env`.

## Hard rules

- **You fix nothing.** No edits to source, tests, README, prompts or `.claude/`. The only file you write is the review report in `docs/reviews/`. Do not commit, push or stash. Do not run formatters or tests that change files.
- **No reviewer fixes anything either.** Say so in every brief. The three hats have no edit tools; the code-reviewer has Bash, so tell it in words not to modify files.
- **Do not soften or merge away disagreement.** Show it.
- **Every dismissal needs a reason**, and the reason must be evidence (a `file:line` you read, a test that covers it, a README line, a command output), not a feeling such as "unlikely" or "low priority". If you cannot give evidence, the item is not dismissed: it goes to "Needs your decision".
- **Verify before you triage.** Before a finding is marked Act or Dismiss, open the `file:line` it cites and confirm the line exists and says what the reviewer claims. A finding whose citation is wrong or invented is recorded as "citation does not hold" with what you actually found there; do not silently drop it and do not silently accept it.
- The blind tester (blackbox-hat) stays blind: never give it code, a diff, file names, or implementation details.

## Step 0: Decide the scope

With **no arguments, the scope is every uncommitted change** (tracked edits and untracked files) in this project. Arguments narrow it. The arguments are in `$ARGUMENTS`.

| Argument | Meaning |
|---|---|
| `--kind K` (repeatable) | Only changes of kind K. Several kinds are a union. Kinds: `code` = `src/`; `tests` = `tests/`; `docs` = `README.md`, `CLAUDE.md`, `docs/`; `prompts` = the files that hold the agents' prompts (`src/claim_copilot/specialists.py`, `supervisor.py`, `writer.py`, `compliance.py`), reviewed for their prompt text and what depends on it; `tooling` = `.claude/`, `pyproject.toml`, `uv.lock`; `data` = `data/`, `evals/`. |
| `paths...` | Only these files or folders, for example `src/claim_copilot/humans.py tests/`. Several are a union. |
| `--staged` | The staged change only (`git diff --cached`); untracked files are left out. |
| `--since REV` | Everything from revision REV to the working tree: its commits, plus uncommitted and untracked changes. |
| `--blackbox` / `--no-blackbox` | Force the black-box tester on or off. See Step 2. |

Combining: kinds and paths together are an **intersection** (`--kind code humans.py` is the code files named humans.py). Kinds with kinds, and paths with paths, are unions. `--staged` and `--since` choose *which* change; the others filter it.

Turn the selectors into a git **pathspec list**. The base is always `.` (this project), followed by exclusions that keep the panel from reviewing its own output and noise: `':(exclude)docs/reviews'` and `':(exclude)**/.DS_Store'`. For kinds and paths, replace `.` with the matching paths (for an intersection, keep only the paths that fall under both). Call this list `SCOPE`.

- An unknown kind, an unknown flag, or a path that does not exist: stop and tell the user the valid choices. Run nothing.
- Say the resolved scope back in one line before gathering ("Scope: --kind code tests, all uncommitted changes") and record it in the report.
- Scoping tells reviewers **what to judge**, not what they may read. They still read surrounding code, because attacks and design problems sit next to the diff. If a reviewer notices a problem **outside** the scope, it must be labelled `OUT-OF-SCOPE` and goes in the report's caveats, not the triage.

## Step 1: Gather the change

1. With the default or a filtered scope, run `git status --short -- SCOPE`, `git diff HEAD --stat -- SCOPE`, and `git ls-files --others --exclude-standard -- SCOPE`. For `--staged` use `git diff --cached` in place of `git diff HEAD` and skip untracked files. For `--since REV` use `git diff REV` in place of `git diff HEAD`, and also `git log --oneline REV..HEAD`. Untracked files are part of the change (read them in full).
2. If the scope matches **nothing**, say so, show what the *whole* uncommitted change contains (`git status --short -- .`) so the user can adjust, and stop. Write no report.
3. The diff is `git diff HEAD -- SCOPE` (or the `--staged` / `--since` form). For untracked files, read each in full.
4. Note, from the conversation, the stated goal of the change in one or two sentences. If the conversation gives none, derive it from the diff and say that you derived it.
5. Today's date: `date +%F`. Report path: `docs/reviews/review-<date>.md`. If that file exists, use `review-<date>-2.md`, then `-3`, and so on. Never overwrite a report. `mkdir -p docs/reviews`.
6. Derive the **behaviour hint for the blind tester**: from the README's own diff only (`git diff HEAD -- README.md`, or the `--staged` / `--since` equivalent, **ignoring the other scope filters**), take the changed lines under *How it behaves* and restate in plain words which promises changed. This hint contains README wording only. If README did not change, the hint is "none".
7. **Does the black-box tester run?** It tests the product's promises through the command line and costs real money (up to six live model runs). Run it when the scope includes `src/` or `README.md`, or `--blackbox` was given. Skip it when the scope contains only tests, tooling, data, or docs other than the README, or `--no-blackbox` was given. When skipped, launch only the other three, and say in the report "blackbox-hat: not run (<reason>)". Never run it on a scope that cannot change behaviour just to fill the panel.

## Step 1b: Tracked-files hygiene (every run, whatever the scope)

A review can only judge what it is shown, and files that should never be in the repository are easy to miss in a diff. On **every** run, check which files git tracks and which untracked files git does not ignore. This check covers the **whole repository, not just the scope**, because ignore rules live in `.gitignore` files that the scope may not touch. It reads only file names, sizes and git's own answers. **Never print or quote the contents of a file**, and never open `.env` or any key file.

Run from the project folder, with `R="$(git rev-parse --show-toplevel)"` (the project may sit inside a larger repository):

1. **Tracked but already ignored** (the strongest signal; an ignore rule exists but the file got in before it, or by force): `git -C "$R" ls-files -ci --exclude-standard`.
2. **Tracked and usually unwanted.** List `git -C "$R" ls-files` and flag names that match: `.DS_Store`; `__pycache__/`, `*.pyc`, `*.pyo`; `.venv/`, `venv/`, `node_modules/`; `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`; `.idea/`, `.vscode/`, `*.swp`; `.env`, `.env.*` **except** `.env.example`; `.claude/settings.local.json`; `*.log`, `*.sqlite`, `*.sqlite3`, `*.db`; `*.pem`, `*.key`, `*.p12`, `*.pfx`; `.ipynb_checkpoints/`; build output (`build/`, `dist/`, `*.egg-info/`).
3. **Tracked and large.** `git -C "$R" ls-files --format='%(objectsize) %(path)'` and flag anything over 500,000 bytes. A lock file such as `uv.lock` is expected: say so rather than flag it, and flag only what is unexpected (data dumps, models, images, notebooks with outputs).
4. **Tracked generated output.** Flag a tracked folder that is produced by a tool rather than written by hand (for example reports, caches, exports), and say whether it is meant to be kept. `docs/reviews/` is written by this skill: note whether it is tracked or ignored, and do not decide for the user (it holds security findings; it may be wanted in history, or not).
5. **Untracked and not ignored** (these will be committed by a careless `git add .`): `git -C "$R" ls-files --others --exclude-standard`, flagging the same junk patterns as in item 2. Also say whether the `.gitignore` that applies to each flagged file is the project's or the repository root's: a rule that exists in the project's `.gitignore` does **not** protect a file one level up.
6. **Rule gaps.** For every flagged path, run `git -C "$R" check-ignore -v <path>`. No output means no rule covers it. Name the `.gitignore` where a pattern should go, and the pattern.
7. **Possible secrets by name only.** Flag tracked or untracked files whose **names** suggest credentials (`*secret*`, `*credential*`, `*token*`, `id_rsa*`, `*.pem`). Do not read them.

Each finding is: the path, why it should probably be ignored or removed, whether it is **tracked** (then ignoring is not enough: it needs `git rm --cached`) or **untracked** (a `.gitignore` line is enough), and the exact pattern and file you would suggest. **You change nothing**: no edits to `.gitignore`, no `git rm`, no `git add`. These findings go to the triage table as rows with IDs `H-1`, `H-2`, … and the same Act / Dismiss / Needs-your-decision rules (a Dismiss needs evidence, for example "`.env.example` is intentionally tracked: `.gitignore:3` un-ignores it").

If nothing is flagged, say so and list what you checked.

## Step 2: Send to the panel at once

In **one single message**, launch all of the panel (all four, or three when Step 1.7 skipped the black-box tester) with the Agent tool, so they run concurrently. Do not wait for one before starting another. Use these `subagent_type` values exactly: `security-hat`, `design-hat`, `blackbox-hat`, `code-reviewer`.

Brief each one:

**security-hat** and **design-hat** (they cannot run commands, so give them everything):
- The stated goal of the change.
- The scope in plain words (for example "only the tests" or "only the officer-flow files"), and the full in-scope diff from Step 1.3, plus the full text or path of each new untracked in-scope file.
- The list of in-scope changed and new files, so they can Read them in full.
- "Judge only the in-scope change, but read whatever you need around it. A problem you find outside the scope: label it `OUT-OF-SCOPE` and keep it short. Review only. Edit nothing. Quote `file:line` for every finding. Use your report format."

**code-reviewer**:
- The stated goal of the change.
- The scope in plain words, and the exact command(s) that produce the in-scope diff (Step 1.3) and the untracked in-scope files, so it reviews the same change as the others and nothing wider.
- "Review that change. Label anything outside the scope `OUT-OF-SCOPE`. Report findings with file and line, most important first, and end with APPROVE or REQUEST CHANGES. Read-only: do not edit, create or delete any file, and do not run anything that does."
- Ask it to number its findings `CR-1`, `CR-2`, … so the report can refer to them.

**blackbox-hat** (blindfold: README *How it behaves* and the CLI only):
- "Test the promises in the *How it behaves* section of README.md. At most six `uv run copilot ask` runs."
- The behaviour hint from Step 1.6, labelled "promises that recently changed, aim here first".
- **Nothing else.** No diff, no file names, no code, no description of how it works, no goal beyond the hint.

If an agent errors, times out, or returns nothing usable, record that in the report ("did not report: <reason>") and, if it is one agent, you may re-launch that one once. Do not substitute your own review for a missing reviewer.

## Step 3: Read the reports

Collect every finding with its source id: `SEC-n` (security-hat), `DES-n` (design-hat), `BB-n` (blackbox-hat), `CR-n` (code-reviewer). If the code-reviewer did not number its findings, number them yourself in the order it gave them.

Then **verify** each finding that has a `file:line`: open the file at that line (Read, or Grep). Record: holds / citation wrong (what is actually there) / holds but the reviewer misjudged it (say why, with evidence). Black-box findings have commands, not lines: do not re-run the product yourself, and do not read code to second-guess them beyond checking the README promise they quote.

## Step 4: Merge and compare

1. **Group duplicates.** The same problem found by more than one reviewer becomes one **issue** (`I-1`, `I-2`, …) listing every source id. Different problems that merely touch the same line stay separate.
2. **Who found what.** Build a matrix: one row per issue, a column per reviewer (SEC, DES, BB, CR), marked with the source id or `-`. An issue found by only one reviewer is worth noting: say which, and whether it is within that reviewer's remit.
3. **Where they disagree.** List every disagreement explicitly:
   - different severities for the same issue (for example SEC says high, DES says nit);
   - one says a thing is a problem, another checked the same thing and called it sound;
   - the black-box tester's PASS versus a code reviewer's claim that the same promise is broken, or the reverse;
   - verdicts that conflict (BLOCK versus APPROVE).
   For each: both positions with their evidence, and, if the evidence settles it, which holds and why. If it does not settle it, say "unresolved" and what would settle it. Do not average the opinions.
4. **Gaps.** Questions a reviewer was supposed to answer but did not, and promises the tester could not run.

## Step 5: Triage table

One row per issue (and one row per finding that does not belong to any group, such as a wrong citation). Columns:

| ID | Issue | Found by | Severity (highest, and who gave it) | Verified | Decision | Reason |

`Decision` is exactly one of:
- **Act**: should be fixed; say what kind (code, test, README, prompt) and what, in a sentence. You do not do it.
- **Dismiss**: you recommend not acting. The reason must be evidence as defined in the hard rules. State what the reviewer got wrong, or what already covers it, with `file:line`.
- **Needs your decision**: a product, risk or taste decision that is the user's; or the evidence does not settle it. State the question to answer.

No row may have an empty Reason. A Dismiss with a weak reason is a defect in the report: change it to "Needs your decision".

Order by severity, then by how many reviewers found it.

## Step 6: Write the report

Write `docs/reviews/review-<date>.md` in this structure. Be plain and factual. Quote reviewers' claims faithfully but condensed; keep their `file:line`.

```
# Review panel: <date>

Change reviewed: <goal in one or two sentences>
Scope: <the resolved scope, the arguments given or "default: every uncommitted change", and the pathspec used>
Not in scope: <changed files that the scope left out, so a reader sees what was not reviewed; "none" for the default>
Files: <in-scope changed and new files>
Reviewers: security-hat (red), design-hat (blue), blackbox-hat (green), code-reviewer
Result: <N issues: X act, Y dismissed, Z need your decision>, plus <K> hygiene findings. <one-line headline>

## 1. What each reviewer found
### security-hat (red), verdict: <their verdict>
<each finding: id, severity, title, where, the attack, and what you verified>
### design-hat (blue), verdict: <...>
<each finding: id, rating, title, where, problem>
### blackbox-hat (green), verdict: <...>
<promises tested, runs used n/6, PASS/FAIL per promise, each BB finding with its command; blindfold kept or not>
### code-reviewer, verdict: <APPROVE | REQUEST CHANGES>
<each finding: id, where, what>
(For any reviewer that did not report: say so and why.)

## 2. Who found what
<matrix of issues by reviewer; then a note on issues only one reviewer saw>

## 3. Where they disagree
<each disagreement with both positions, the evidence, and the outcome or "unresolved: needs X">

## 4. Triage
<the table, including the H-n hygiene rows; every Reason filled>

## 5. Tracked-files hygiene
<what Step 1b checked (the repository root used, how many tracked files), and each finding H-n: path, tracked or untracked, why, and the suggested pattern and `.gitignore`; or "nothing flagged" with the list of checks run. Expected-and-fine items (for example `.env.example`, `uv.lock`) are named with their evidence so the reader sees they were considered>

## 6. Gaps and caveats
<unanswered questions, untested promises, citations that did not hold, anything the panel could not see (for example the black-box tester could not run without a model key), a reviewer that was skipped and why, and OUT-OF-SCOPE observations (short, not triaged)>
```

## Step 7: Tell the user

Reply briefly: the path of the report, the scope that was reviewed (and what the scope left out, if anything), the counts (issues, Act, Dismiss, Needs your decision), any tracked-files hygiene findings (or that none were found), the top three things to look at, and any disagreement that stays unresolved. Say plainly that nothing was changed except the report file (in particular, no `.gitignore` edit and no `git rm`). Do not paste the whole report.
