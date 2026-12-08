# Building agents you can trust, with Claude Code

The claim copilot is a LangGraph multi-agent system that answers *"Will my claim get paid, and how much?"* for a (fictional) health insurer. Here it is a real codebase, and you improve it **through Claude Code**, chapter by chapter, without writing Python by hand: Claude writes the code, and you make sure it is right.

![The claim copilot's agent graph as you start: a supervisor routes work to claim_estimator, customer_agent, policy_expert and decision_writer; the writer can ask the customer, and the compliance reviewer can send a rejection to human_review, which leads only to the end.](assets/claim-copilot-agent-graph-starter.jpeg)

## What is in each folder

| Folder | What you do there |
|---|---|
| [`0-prototype-to-codebase/`](0-prototype-to-codebase/README.md) | *(self-study)* How the codebase was made from a prototype notebook and a PRD, with Claude Code |
| [`1-the-officer-only-approves/`](1-the-officer-only-approves/README.md) | Tour the codebase, and see that the human reviewer can only say yes |
| [`2-officer-feedback/`](2-officer-feedback/README.md) | Write the acceptance test yourself, then let the officer send drafts back with feedback |
| [`3-checking-ai-code/`](3-checking-ai-code/README.md) | Catch AI slop: `/self-verify`, a review panel of subagents, triage, security fixes |
| [`4-langsmith-tracing/`](4-langsmith-tracing/README.md) | See inside every run with LangSmith |
| [`5-user-feedback/`](5-user-feedback/README.md) | Record customer ratings and officer actions as feedback |
| [`6-evaluating-the-policy-agent/`](6-evaluating-the-policy-agent/README.md) | A dataset, evaluators (openevals) and LangSmith experiments, compared side by side |
| [`7-caching/`](7-caching/README.md) | Find repeated work with subagents, cache it safely, and prove nothing broke |
| [`8-guardrails/`](8-guardrails/README.md) | Input and output guardrails: Presidio, the OpenAI Moderation API, Guardrails AI |
| [`9-gradio-ui/`](9-gradio-ui/README.md) | *(optional)* A web UI |
| [`claim-copilot/`](claim-copilot/README.md) | **The codebase you work in.** Open this folder in VS Code. |
| `claim-copilot-final/` | The finished version, for reference and catch-up. Do not work in it. |
| `assets/` | Images used in these READMEs |

Each chapter's README has the class notes, the prompts to give Claude Code, what you should see, notes for after class, and further reading.

---

## Setup (do it before the session: about 20 minutes, 300 MB of downloads)

Works on Windows 10/11, macOS and Linux.

### You need

- **VS Code** with the **Claude Code** extension (signed in).
- **Git.** On Windows, install [Git for Windows](https://git-scm.com/downloads/win): Claude Code runs shell commands through its Git Bash.
- **uv** (below).
- An **OpenAI API key** with a little credit (a full day costs well under US$1), and a free **LangSmith API key** (https://smith.langchain.com → *Settings → API Keys*). An OpenRouter key also works for the model, but the Moderation API in chapter 8 needs an OpenAI key.

### uv: Python and dependencies in one tool

[uv](https://docs.astral.sh/uv/) installs the right Python (3.12, from `.python-version`) and every dependency into a project-local `.venv`, exactly as pinned in `uv.lock`, so every machine gets the same environment. `uv sync` builds or updates that environment; `uv run <command>` runs a command inside it, so you never activate anything. Dependencies are declared in `pyproject.toml`: the main ones, two *extras* (`guardrails`, `ui`) and a `dev` group (pytest, ruff, openevals). Always sync with `uv sync --all-extras`: a plain `uv sync` removes the extras. Add a library with `uv add NAME --no-sync` followed by `uv sync --all-extras`, never `pip install`.

```shell
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Open a new terminal afterwards and check `uv --version`.

### Get the code and configure it

```shell
git clone https://github.com/singhsidhukuldeep/policyBazaar-multiAgent.git
cd policyBazaar-multiAgent/claim-copilot
cp .env.example .env
```

(`cp` works in PowerShell too. On Windows, keep the clone in a short path outside OneDrive, such as `C:\code\`: virtual environments have long paths and many small files.)

**`.env`** holds every setting and secret, and `.env.example` documents each one, including those later chapters use. The code reads it in exactly one place, `src/claim_copilot/config.py`, and `.env` wins over variables already set in your shell. It is git-ignored, and the project's Claude Code settings deny Claude from reading it. Fill in two lines now: `OPENAI_API_KEY` and `LANGSMITH_API_KEY`. (OpenRouter: set `PROVIDER=openrouter` and `OPENROUTER_API_KEY`. LangSmith EU accounts: set `LANGSMITH_ENDPOINT=https://eu.api.smith.langchain.com`.)

### Install and check

```shell
uv sync --all-extras
uv run pytest
uv run copilot ask "My mother needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room they have offered costs Rs 8,000 per day. How much of this will my policy pay?" --customer CUST-1001
```

- `uv sync --all-extras` installs Python 3.12 and everything, including both extras (a few minutes the first time).
- `uv run pytest` must end with **`19 passed, 5 deselected`**. These are the offline tests: no key, no network, about a second. The 5 deselected ones are live tests (`uv run pytest -m live`), which call the real model.
- The question takes 30 to 60 seconds and should end with **`partially_covered`** and **Rs 2,00,000**. If it does, you are ready.

Then open the **`claim-copilot`** folder in VS Code (not the outer folder: Claude Code works on the folder you open, and the project's `.claude/` settings only apply there).

---

## How the chapters work

- **Every step is a prompt for Claude Code:** copy the box into the Claude Code panel. Claude runs the commands, and each prompt shows the command it will run, so you always see what happens. Two exceptions, on purpose: in chapter 2 you write one test file yourself, and in chapter 4 you edit `.env` yourself, because Claude Code is not allowed to read it.
- 🗺️ means **Plan mode**: Claude reads and plans, but changes nothing until you approve. In VS Code, use the mode indicator under the prompt box or start the message with `/plan`. In a terminal session, `Shift+Tab` (on some Windows terminals, `Alt+M`).
- **New skills and subagents:** a skill you create appears by itself (if it does not, type `/reload-skills`). A subagent you create needs a **new conversation** (the `+` in the Claude Code panel).
- **Windows:** Claude Code runs every command in its own shell, so the quoting problems of Windows PowerShell never come up.

| Ask Claude Code | It runs |
|---|---|
| *Run the offline tests.* | `uv run pytest` (about a second) |
| *Run the live test for Neha.* | `uv run pytest -m live -k neha` (the real model) |
| *Ask the copilot, as CUST-1001: …* | `uv run copilot ask "…" --customer CUST-1001` |
| *Show me the demo customers. / Show me the graph.* | `uv run copilot customers` / `uv run copilot graph` |
| *Undo every uncommitted change, but keep .env.* | `git restore .` then `git clean -fd` |

| If… | then… |
|---|---|
| `OPENAI_API_KEY is empty` | you filled `.env.example`; fill `claim-copilot/.env` |
| `uv` is not found | open a new terminal (and restart VS Code) after installing |
| LangSmith returns 401/403 | check the key and, for EU accounts, `LANGSMITH_ENDPOINT` |
| Claude does not see a skill or subagent you just made | skill: type `/reload-skills`; subagent: start a new conversation |
| a live test fails once | models vary: run it again; if it fails twice, read the failure with Claude |

### If you fall behind

Ask Claude Code, in `claim-copilot`:

```text
Replace my src/, tests/, evals/, docs/, pyproject.toml, uv.lock and CLAUDE.md with the versions in ../claim-copilot-final, and copy ../claim-copilot-final/.claude/agents and ../claim-copilot-final/.claude/skills into my .claude/. Keep my .env. Then run uv sync --all-extras and uv run pytest.
```

Allow it to read the folder next to yours. If you catch up before chapter 8, set `GUARDRAILS_ENABLED=false` in `.env` until chapter 8. The finished version already contains chapter 7's caches; if you catch up before it, do chapter 7 as a review of those caches.
