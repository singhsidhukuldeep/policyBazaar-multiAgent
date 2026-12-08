# Chapter 0 · From a prototype notebook to a codebase

> **What this is:** how the `claim-copilot` codebase was made from a prototype notebook and a PRD, with Claude Code. **Self-study:** this chapter is not covered in the session. Read it, and try it yourself when you have an afternoon.
> **In this folder:** [`claim-copilot-prototype.ipynb`](claim-copilot-prototype.ipynb) (the prototype) and [`PRD.md`](PRD.md) (the requirements for the codebase).

---

## Class notes

### A prototype is not a product

A notebook is the right tool to explore an idea: run a cell, look, change, run again. The claim copilot started that way. It is the wrong shape for a team:

| In the notebook | In the codebase |
|---|---|
| State lives in cells, run in a particular order | Modules with one job each, importable and reusable |
| Checked by reading the output | Offline tests in seconds; live tests against the real model |
| Keys typed into a cell | Settings in `.env`, read in one place (`config.py`) |
| One person at a time; changes are hard to review | Small diffs, reviewed like any code |
| Runs only inside Jupyter | A service layer (`Copilot`) and a command line (`copilot`) |
| The behaviour is whatever the cells did | A README that says how it behaves, with expected answers that the tests check |

### Two inputs, two different jobs

A coding agent needs two things to turn a prototype into a codebase, and each answers a different question:

- **The prototype answers "how does it behave?"** Its prompts, tools, routing and outputs are the reference. If the codebase answers Amit's knee replacement question with anything other than Rs 2,00,000, the port is wrong.
- **The PRD answers "what are we building, for whom, and what is out of scope?"** The goal, the non-goals, the constraints, and how we will know it is done.

Without the PRD, the agent guesses the scope: it adds a web UI nobody asked for, "improves" prompts, picks a framework, or fixes behaviour on the way. Without the prototype, it guesses the behaviour.

### Keep the PRD short

[`PRD.md`](PRD.md) fits on one page, on purpose. It says only what the prototype cannot say:

1. **Why, and the goal**, in a few sentences.
2. **Non-goals:** what must *not* happen. Here: no behaviour changes, no new features. This is the line that does the most work.
3. **Constraints:** Python version, package manager, platforms, where secrets live.
4. **Done when:** checks you can *run*: commands that must pass, and answers that must match.

What it deliberately leaves out:

- **The behaviour.** The notebook already shows it. Two descriptions of the same behaviour will disagree, and the agent then has to guess which one wins.
- **The design.** Which modules, which classes, which files: that is the agent's plan, which you review in Plan mode (step 2). A PRD that designs the code ties the agent's hands without making the result any easier to check.

A long, detailed PRD feels thorough, but it goes stale, contradicts the prototype, and buries the few lines that matter.

### The rule of a port: change the structure, not the behaviour

A port that also fixes things cannot be verified, because "same answers as the prototype" stops being the test. So the PRD says: copy the behaviour, including known limitations, and write each limitation down instead of fixing it. That is why `claim-copilot/` still has the bug chapter 1 starts with, and why its fix arrives later as a change of its own, with its own test.

### What the plan produced: from notebook part to module

This layout is not in the PRD. Claude proposed it in Plan mode (step 2), and a person reviewed it.

| Module | Job | Notebook part |
|---|---|---|
| `config.py` | Settings from `.env`; model and embedding clients | 0 |
| `data.py` | Customers; one chunk per clause; the vector index | 3, 4.1 |
| `tools.py` | The four tools; the calculator's arithmetic as a plain, testable function | 4 |
| `state.py` | `ClaimState` | 2.2 |
| `specialists.py` | The three specialists, their prompts and node functions | 5 |
| `supervisor.py`, `writer.py` | The supervisor and the decision writer | 6 |
| `compliance.py` | Rule-based checks (testable) and the judged review | 8 |
| `humans.py` | `ask_customer` and `human_review` | 9.1 |
| `graph.py` | Wiring and routing | 9.2, 9.3 |
| `app.py`, `cli.py` | Service layer and command line | new |

---

## How it was done, step by step

The work runs in an empty folder that holds three things: the notebook, `PRD.md`, and the `data/` folder (policy wordings and customers). Each step below is a prompt to Claude Code. Steps marked 🗺️ run in Plan mode. Commit after every step, so each one can be reviewed and undone on its own.

### Step 1 · Understand the prototype 🗺️

```text
Read claim-copilot-prototype.ipynb and PRD.md. Do not create any files.
1. List every part of the notebook and what it defines: state, data loading, tools, agents, prompts, routing functions, the graph, and the example runs with their outputs.
2. List every hidden dependency between cells (a variable defined in one cell and used in a later one).
3. List the expected answers the notebook's runs produce, with the customer and the question.
4. List anything in the notebook that conflicts with the PRD, or that the PRD does not cover.
```

Step 4 matters most: every conflict you settle now is a guess the agent will not make later.

### Step 2 · Plan the repository from the PRD 🗺️

```text
Plan the repository that PRD.md asks for, built from the notebook. Do not write code yet.
For each module: its one job, what it contains from which notebook cells, and what it imports. Show how the code avoids needing an API key at import time. List the offline tests (what each one proves) and the live tests (one per scenario in the PRD's "Done when" table). List anything you would do differently from the notebook, and why; the PRD's non-goals say behaviour must not change, so expect that list to be short.
```

Review the plan before approving it:

- [ ] One module per job (compare with the table above); no framework or class hierarchy the notebook did not have.
- [ ] Prompts copied **verbatim**. No "improvements".
- [ ] Clause IDs and calculator output stay tool artifacts, never parsed from model text.
- [ ] Models, embeddings and the index are created on first use, so tests need no key.
- [ ] Nothing is fixed on the way, not even something that looks wrong (the claims officer step, for example).

### Step 3 · Scaffold the project with uv

```text
Scaffold the project as planned: pyproject.toml managed by uv (Python 3.12, the pinned versions from the notebook's install cell, a `copilot` script, pytest and ruff as dev dependencies, a `live` pytest marker that is skipped by default), .python-version, .gitignore (.env, .venv, caches), and .env.example documenting every setting the code reads. Run uv sync --all-extras and show me the result.
```

### Step 4 · Port the code, one module at a time

```text
Port the notebook into src/claim_copilot/, in the order of the plan: config, data, tools, state, specialists, supervisor, writer, compliance, humans, graph, app, cli. Copy every prompt character for character. After each module, run uv run ruff check . and stop if it fails. Do not change behaviour; if something in the notebook looks wrong, add it to a list for me instead of fixing it.
```

Then check the most important acceptance criterion yourself:

```text
Write a short script, outside src/, that extracts every *_PROMPT string from the notebook and compares it with the same constant in src/claim_copilot/. Run it and show me the result.
```

### Step 5 · Tests

```text
Add the tests from the plan. Offline (no key, no network): the calculator's exact amounts for each acceptance scenario, every rule in rule_based_issues, both routing functions, and the two pauses. Live (marked live): one test per scenario in the PRD's "Done when" table. Run uv run pytest, then uv run pytest -m live, and report both results honestly.
```

### Step 6 · The documents a team needs

```text
Write the team documents from the PRD and the code as it now is:
- README.md: what the copilot does (the team of agents as a table and a diagram), how to install, run and test it, the repository map, and a section "How it behaves": what a customer or an officer can rely on, observable from outside, with the expected answers from the PRD's "Done when" table.
- CLAUDE.md: the commands, the module map, and the rules of this codebase (amounts only from the calculator; code for rules, models for judgement; artifacts not model text; prompts are behaviour; the README changes with the behaviour; never read .env).
- .claude/settings.json: tests, lint and the CLI run without asking; uv add and git commit ask first; reading .env is denied.
```

### Step 7 · Check parity, then review

Run the acceptance scenarios and compare every answer with the notebook's output. Then ask for an independent review:

```text
Use a subagent with a fresh context to compare the notebook with src/claim_copilot/, cell by cell. Report any behaviour that differs: a changed prompt, a different default, a missing step, a tool that returns something different. Do not fix anything.
```

---

## Try it yourself

1. Make an empty folder **outside** this repository, for example `my-copilot`.
2. Copy into it: `claim-copilot-prototype.ipynb` and `PRD.md` from this folder, and the whole `claim-copilot/data/` folder.
3. Open it in VS Code, run `git init` in its terminal, and work through steps 1 to 7.
4. Compare your result with `claim-copilot/`. Names and layout will differ, and that is fine. The acceptance scenarios must not.

Budget an hour or two, and a few US cents of model calls for the live tests.

### Running the prototype notebook

- **Easiest:** upload it to [Google Colab](https://colab.research.google.com/). It installs its packages and downloads its data by itself, and asks for your key.
- **On your machine,** with the codebase's environment (which already has the libraries), from the **repository root** (Jupyter only opens files below the folder it starts in):

  ```text
  Start Jupyter Lab in the background with this command, run from the repository root, and give me the address it prints:
  uv run --project claim-copilot --with jupyterlab jupyter lab 0-prototype-to-codebase/claim-copilot-prototype.ipynb
  ```

  Then, in the notebook: skip the first install cell (the packages are already installed); in the key cell, set `PROVIDER = "openai"` if you use an OpenAI key; and in the data cell, set `DATA_DIR = Path("../claim-copilot/data")`.

---

## After class

**Remember**

- A prototype tells an agent **how it behaves**. A PRD tells it **what to build and what not to**. Give it both.
- **Keep the PRD to a page.** Non-goals and checks you can run do the most work. Leave the behaviour to the prototype and the design to the plan.
- **Change the structure, not the behaviour.** Port first, verify parity, then improve one change at a time, each with its own test.
- Make the port **verifiable**: fixed demo data, expected answers, and a script that proves the prompts are unchanged.
- Plan in Plan mode, build in small steps, commit after each, and get an independent review at the end.

**Common mistakes**

- Writing a long PRD that restates the notebook and designs every module. It goes stale, contradicts the prototype, and hides the lines that matter.
- Asking for "a clean, production-ready version" of the notebook. The agent will redesign it, and nothing can be checked against the original.
- Letting the agent "fix" the prototype's bugs during the port. Each fix should be its own change, with its own test.
- Skipping the parity check because the tests are green. The tests were written by the same agent, from the same understanding.

**Try at home**

- Write a PRD for a notebook of your own. Then ask Claude Code in Plan mode: *"What in this PRD is ambiguous, and what would you have to guess?"* Fix those parts before building.
- Change one non-goal in `PRD.md` (for example, allow a web UI) and watch how the plan in step 2 changes.

---

## Learn more

- [Claude Code best practices](https://www.anthropic.com/engineering/claude-code-best-practices): explore, plan, code, commit; specific instructions; giving Claude a way to verify its work.
- [Claude Code: common workflows](https://code.claude.com/docs/en/common-workflows): understanding a codebase, Plan mode, refactoring.
- [uv: working on projects](https://docs.astral.sh/uv/guides/projects/) and [using uv with Jupyter](https://docs.astral.sh/uv/guides/integration/jupyter/).
- [Atlassian: what a product requirements document is](https://www.atlassian.com/agile/product-management/requirements).
- [Lenny's Newsletter: PRD and one-pager templates and examples](https://www.lennysnewsletter.com/p/prds-1-pagers-examples).
- [LangGraph overview](https://docs.langchain.com/oss/python/langgraph/overview): the framework the copilot is built on.
