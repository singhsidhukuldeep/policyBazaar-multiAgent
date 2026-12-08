# Chapter 7 · Stop repeating expensive work: caching, found and checked with subagents

> **Goal:** let Claude Code's subagents find every place where the copilot repeats the same expensive work, decide yourself which ones are safe to cache, add the caches, and prove nothing broke: tests, plus a new experiment compared with chapter 6.
> **Time:** about 25 minutes. **Work in:** `claim-copilot`.

---

## Class notes

### The symptom

In chapter 4 you noticed that one `search_policy_wording` step takes more than a second. Searching 132 clauses that are already in memory should take a few milliseconds. The reason: the function that builds the clause index **builds it again on every call**, which means sending all 132 clauses to the embedding model again, on every search, for every question. Nothing is wrong with the answers. It is slower, and it costs money, all day long.

### What a cache is

A **cache** remembers the result of work so that the next call can reuse it. In Python the simplest cache is one line above a function:

```python
from functools import lru_cache

@lru_cache
def get_vector_store():
    ...   # runs the first time only; every later call returns the same object
```

`lru_cache` keys the remembered result on the function's **arguments**. Same arguments → the remembered result, without running the function again.

### When a cache is safe, and when it is a bug

Caching is easy to add and easy to get wrong. A cache is safe only if **all** of these are true:

| Ask | If the answer is no… |
|---|---|
| Does the function give the **same result every time** within one process? | A cache returns stale or wrong results. |
| Is the result the same for **every customer and every conversation**? | One customer could be served another customer's data. |
| Is it independent of **settings read at call time** (for example a switch in `.env` that tests change)? | Turning a setting off would no longer work. |
| Are the arguments **hashable** (strings, numbers, not lists or dicts)? | `lru_cache` raises an error. |
| Will nobody **change** the returned object? | One caller's change silently leaks into every other caller. |
| Is the work **actually expensive**? | The cache adds risk and saves nothing. |

> "There are only two hard things in computer science: cache invalidation and naming things." (Phil Karlton). A wrong cache is worse than a slow one.

### Vibe coding, with guard rails

This chapter is deliberately loose at the start: you describe the *goal*, and let Claude Code explore. That style is often called vibe coding. It is fast, and it is safe only with the guard rails from chapters 2, 3 and 6 around it:

1. **Explore in parallel.** Several subagents each search one part of the codebase and report candidates.
2. **You decide.** Every candidate goes through the safety table above. Nothing is cached because "it might help".
3. **Prove it.** A test that fails without the cache, every existing test green, and an experiment that shows the same scores at lower latency.

---

## Do it

### 7.1 See the cost

Open your **baseline** experiment from chapter 6 in LangSmith, open one row's trace, and click a `search_policy_wording` step. Note its latency: more than a second, to search 132 clauses that are already in memory. The OpenAI usage page tells the same story: far more embedding requests than there are clauses.

### 7.2 Find the candidates with subagents 🗺️

```text
/plan Each search_policy_wording step takes more than a second, but searching 132 clauses in memory should take milliseconds, and we're making far more embedding requests than we have clauses. Find out why, but don't change anything.

Use three Explore subagents in parallel, one per area: the first on src/claim_copilot/config.py and data.py; the second on tools.py and the agents, so specialists.py, supervisor.py, writer.py and compliance.py; and the third on app.py, cli.py and evals/.

Each one lists every function that does expensive work which could give the same result on every call within one process, like reading files, building indexes, calling an embedding model, creating model clients or building agents, with the file:line, how often it runs for one customer question, and roughly what it costs.

Then put their findings together in one table: function, what it costs, calls per question, safe to cache?, and why. A function is NOT safe to cache if its result depends on the customer, the conversation, the time or a setting read at call time, if its arguments aren't hashable, if callers might change the object it returns, or if it's cheap anyway.
```

If Claude then asks whether to go ahead with a plan, choose **No, keep planning**. This step only explores. First you check the table, in 7.3.

### 7.3 You decide

Read the table against the safety table in the class notes, and push back where you disagree. Good questions to ask Claude:

- *"Who calls this function, and with which arguments? Could two customers get the same result?"*
- *"Does anything change the object this function returns?"*
- *"Does a test change this setting with monkeypatch? What happens to that test if we cache it?"*
- *"How much time does caching this actually save per question?"*

If the table proposes caching something per customer or a setting read at call time, push back. Send whichever applies:

```text
You're proposing to cache get_policy_details. Who calls it, and for which customer? What would the second customer see? Take it off the list.
```

```text
guardrails_enabled() and tracing_enabled() read .env at call time on purpose, and the tests change them with monkeypatch. Don't cache those.
```

Write down your final list: what you will cache, and what you will **not** cache and why.

### 7.4 Add the caches, and a test that proves one

When the list is right, switch the mode back, with the mode selector under the prompt box. Then:

```text
Okay, cache exactly the functions we agreed on with functools.lru_cache, and nothing else. Add a one-line comment where it helps a reader see why a cache is safe.

Then add tests/test_caching.py with three tests. One that fails if the policy index is embedded more than once over three searches: replace the embedding model with a counting fake built on langchain_core.embeddings.DeterministicFakeEmbedding, and clear the index cache before and after the test so other tests aren't affected. One that checks the customer tools aren't cached. And one that checks a setting read at call time, for example LANGSMITH_TRACING, still takes effect when the environment changes.

Then run /self-verify.
```

### 7.5 Prove nothing has gone wrong

Three checks, from cheapest to most convincing:

```text
Let's prove nothing broke. Run the offline tests, the live test for Amit, and the policy agent experiment again, called cached. Tell me how each one went, with the experiment's averages and its link.
```

In LangSmith, compare **cached** with **baseline** (Datasets & Experiments → claim-copilot-policy-agent → select both → Compare):

- **Scores:** the same, within noise. Caching cannot change what the model says: the clause index is identical. If one row differs, open it: it is the model's run-to-run variation, not the cache. (Run it again to see.)
- **Latency:** lower. Open a trace: after the first search, a `search_policy_wording` step now takes a fraction of the time.

### 7.6 Ask an independent reviewer

```text
Can you get the design-hat subagent to review my uncommitted caching change? For each cache: could it return stale data, share a mutable object between callers, hide a setting that's meant to be read at call time, or keep personal data in memory? And is anything cached that's cheap anyway?
```

Then commit:

```text
Let's commit, with a message that summarises the caching change.
```

---

## Check yourself

- [ ] You can name three things that are now built once per process, and one thing you decided **not** to cache, with the reason.
- [ ] Your caching test fails if you remove the cache from the index (try it, then put the cache back).
- [ ] The **cached** experiment has the same scores as **baseline**, and lower latency.

---

## After class

**Remember**

- Cache **expensive, unchanging, shared** work: model clients, indexes, compiled agents, data loaded from files.
- Never cache anything that depends on **who is asking, what they said, when they asked, or a setting read at call time**.
- `lru_cache` returns the **same object** every time. If any caller changes it, every later caller sees the change.
- Caches make tests share state: clear them (`function.cache_clear()`) in tests that replace what they cache.
- Prove a performance change with **measurements** (a trace, an experiment's latency) and prove its safety with **tests and an unchanged evaluation**. "It feels faster" is not evidence.
- Subagents are excellent explorers. They find candidates quickly and in parallel. The decision about what is safe stays with you.

**Common mistakes**

- Caching a function that takes the conversation (a list) as an argument: `TypeError: unhashable type`.
- Caching a check that reads a switch from `.env`, so switching it off stops working, and the tests that monkeypatch it fail in a confusing order.
- Caching per-customer lookups "because they are slow". The first customer's answer is then everyone's.
- Caching model answers. Models are not deterministic, and a cached answer never sees the customer's new details.

**Try at home**

- Ask Claude Code to ask the copilot three questions in one Python process and then show `cache_info()` for each cached function. How many hits and misses?
- Discuss with a colleague: the customer records are cached for the life of the process. In production, when would that be wrong, and what would you do instead?

---

## Learn more

- [Python: functools.lru_cache and functools.cache](https://docs.python.org/3/library/functools.html), the official reference.
- [Python FAQ: how do I cache method calls?](https://docs.python.org/3/faq/programming.html), including the pitfalls of caching methods.
- [Real Python: caching in Python using the LRU cache strategy](https://realpython.com/lru-cache-python/).
- [Martin Fowler: Two hard things](https://martinfowler.com/bliki/TwoHardThings.html), on cache invalidation.
- [Claude Code: subagents](https://code.claude.com/docs/en/sub-agents), including the built-in **Explore** subagent for read-only searches.
- [Claude Code: common workflows](https://code.claude.com/docs/en/common-workflows): exploring a codebase, and parallel work.
