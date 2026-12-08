# Chapter 6 · Evaluate the policy agent with LangSmith experiments

> **Goal:** measure the policy agent on a fixed set of questions, store each run as a LangSmith **experiment**, then change the agent and let a side-by-side comparison decide whether the change ships.
> **Time:** about 35 minutes. **Work in:** `claim-copilot`, with `LANGSMITH_API_KEY` in `.env`.
> **The library you learn:** [openevals](https://github.com/langchain-ai/openevals), LangChain's ready-made evaluators, used with LangSmith's `evaluate()`.

---

## Class notes

### Why evaluate one agent on its own?

The copilot is a team. When a final answer is wrong, the cause could be any agent. Testing a **component** on its own tells you exactly which one, and it is faster and cheaper than running the whole team. We start with the **policy agent** (`policy_expert` in the code): every rule the team applies comes from the clauses it finds. If it misses the co-payment clause, nobody downstream can put it back.

The policy agent reads the most text of any agent, so it costs the most. Can it be made cheaper without making it worse? Without measurement that is a matter of opinion. With an evaluation, it is a comparison.

### The four pieces of an evaluation

```
  dataset                   target                    evaluators                experiment
  questions with a    ──►   the thing we test   ──►   functions that score ──►  every answer and every score,
  known right answer        (the policy agent)        one answer each           kept in LangSmith, comparable
```

| Piece | Here | Who owns it |
|---|---|---|
| **Dataset** | `evals/policy_questions.json`: 10 questions written by hand from the policy wordings. Each has `inputs` (the question and the customer), `outputs` (the **reference**: the clauses that decide it, and a reference answer) and `metadata` (the topic). | **People**, not the AI. A wrong reference makes every experiment wrong. |
| **Target** | A function that runs the policy agent's node exactly as the graph runs it, and returns its report, the clause IDs its searches returned, and the text of those clauses. | Code |
| **Evaluators** | `clause_recall` (code), `correctness` and `groundedness` (LLM judges from openevals). | Code, and a judge model |
| **Experiment** | One run of the target over the whole dataset, with every score, the latency, the tokens and the cost. | LangSmith |

### Code where a rule can be written, a judge for the rest

| Evaluator | Kind | The question | Needs the reference? |
|---|---|---|---|
| `clause_recall` | Plain code | Of the clauses that decide this question, what share did the searches return? | Yes (the expected clauses) |
| `correctness` | LLM judge, `CORRECTNESS_PROMPT` | Does the report agree with the reference answer a person wrote? | Yes |
| `groundedness` | LLM judge, `RAG_GROUNDEDNESS_PROMPT` | Is every statement in the report supported by the clauses it retrieved? | No |

A code evaluator gives the same answer every time, costs nothing, and never needs a second opinion. A **judge** is a model with a rubric. It can grade what code cannot, but it can also be wrong, so you read its reasoning before you trust its score.

Two judges, two different questions. **Grounded is not the same as correct.** A report that faithfully quotes the clauses it found, but never found the co-payment clause, is grounded *and* wrong. Watch for exactly that in experiment 2.

### Keep the judge fixed

The judge runs on `JUDGE_MODEL` (in `.env`), which never follows `MODEL`. When you compare two versions of an agent, the only thing allowed to change is the agent. Change the judge too and you cannot tell which one moved the scores.

---

## Do it

### 6.1 Read the dataset: you own the answer key 🗺️

```text
/plan Have a look at evals/policy_questions.json, without changing it. Give me one line per example: who's asking, on which plan, what it tests and which clauses it expects. Then tell me which ones need several clauses at once, and why those are the hardest for the search.
```

If Claude then asks whether to go ahead with a plan, choose **No, keep planning**. This step only explores.

Now check two references **yourself**. Claude shows you the text; you judge it:

```text
Show me clause SLV-2.7 from the Silver policy word for word, next to the reference answer for the childbirth question. Then the same for the Gold maternity question and clause GLD-2.7. Don't judge them, I will.
```

Would you sign these references off?

### 6.2 Plan the evaluation 🗺️

```text
/plan I want to measure the policy agent on its own, with LangSmith experiments. Put it in evals/policy_expert.py, as one command that takes a name for the experiment.

Upload evals/policy_questions.json once as the dataset claim-copilot-policy-agent, and only add new questions on later runs; never change the file. For each question, run the real policy agent node the way the graph does, with the question and a customer record our code writes from customers.json, and keep its report, the clauses it found, and their text.

Score three things: clause_recall in plain code, meaning how many of the expected clauses it found, and correctness and groundedness with openevals judges. The judge gets its own JUDGE_MODEL setting, so changing MODEL never changes the judge. Store the model, the clauses per search, a short hash of the prompt and the judge model with each experiment, print the averages and the examples that lost points, and make sure the printing works on Windows.

Add offline tests, including that every expected clause really exists and belongs to the customer's plan. openevals is already installed. Add the command to CLAUDE.md and the README.
```

Claude ends by asking whether to go ahead. **Before you approve**, check: the judge model is separate from `MODEL`; the dataset file is never rewritten; the target calls the **real** node (not a copy of its prompt); the offline tests check the dataset itself. If the judge reuses the agent's model, choose **No, keep planning** and push back:

```text
The judge shouldn't use get_llm(), or changing MODEL changes the judge too. Give it its own get_judge_llm() that reads JUDGE_MODEL.
```

### 6.3 Build it

When the plan is right, approve it: Claude leaves Plan mode and starts building. When it has finished:

```text
Now run the linter and the offline tests and tell me how they went. Don't run the experiment yet.
```

### 6.4 Experiment 1: the baseline

```text
Run the experiment and call it baseline. Show me the averages, the examples that lost points with the judge's reasons, and the link.
```

It takes one to two minutes and costs about one US cent. It prints the averages, the examples that lost points, and a link.

**You should see**, roughly (models vary a little): `clause_recall` 1.00, `correctness` 0.9 to 1.0, `groundedness` 0.9 to 1.0.

In LangSmith, open **Datasets & Experiments → claim-copilot-policy-agent**, then your experiment:

1. Each row is one question: its input, the reference, the agent's report, and three scores. The columns also show latency, tokens and cost.
2. Click a row, then open its **trace**: the same tree as chapter 4, for the policy agent alone. How many searches did it run?
3. Click a score below 1 and read the judge's **reasoning**. Then read the report yourself. **Who is wrong: the agent, or the judge?** Both happen.

### 6.5 Experiment 2: make the agent cheaper, and measure it

The cheapest idea is to search less. Make the change and measure it:

```text
Let's make the policy agent cheaper. In its prompt, replace the paragraph about searching separately for each topic with exactly: "To keep costs down, search only once, with one query that covers the whole question." Nothing else. Then run the experiment again as one-search and show me the averages and what lost points.
```

In LangSmith, select **both** experiments and choose **Compare**. Look at three things:

- **Cost and latency:** much lower. Tempting.
- **`clause_recall` and `correctness`:** lower, on the questions that need several clauses. Open the knee replacement row: did the report still mention the 20% co-payment for patients aged 60 and over? Without it, Amit's estimate would be Rs 50,000 too high.
- **`groundedness`:** the same, or even higher. Every statement the cheaper agent made was supported by what it found. It just did not find enough. Grounded is not the same as correct.

Decide: does this change ship? Then undo it:

```text
Undo that prompt change and show me the file is back to how it was.
```

### 6.6 (optional) A cost cut that might be safe

```text
Let's try another cut: make each policy search return 2 clauses instead of 4, nothing else, and run the experiment again as two-clauses.
```

Compare all three experiments. Did the scores hold? How much did the cost really fall? Open a trace and count the searches: the agent may have searched **more often** to make up for it. Keep the change or undo it, based on what you see.

---

## Check yourself

- [ ] You can name the four pieces of an evaluation, and say who owns the dataset.
- [ ] You have at least two experiments on `claim-copilot-policy-agent`, and you compared them side by side.
- [ ] You read one judge's reasoning and decided whether you agreed with it.
- [ ] You can explain why `groundedness` did not fall when the cheaper agent missed a clause.

---

## After class

**Remember**

- **An evaluation has four pieces**: dataset, target, evaluators, experiment. An experiment is one version of the agent, scored on the same questions as every other version, so any two can be compared.
- **The dataset is the most important piece, and people own it.** Keep it small enough to run after every change, and grow it from real failures: every officer send-back (chapter 5) is a candidate example.
- **Use code wherever a rule can be written** (`clause_recall`), and a judge only for what is left. Then check the judge: read its reasons, and test it on answers whose verdict you already know.
- **Keep the judge fixed** when comparing experiments.
- **Grounded is not correct.** A judge with no reference cannot see what is missing.
- **One run is one sample.** A one-point difference on 10 questions may be noise. Read the row, or run with `num_repetitions=3` in `client.evaluate` to average three runs.
- An experiment is how you say **"no, with evidence"** to a well-meant change. It is also how you say yes.

**Common mistakes**

- Letting the AI write, or "fix", the reference answers. Then the test agrees with the model by construction.
- Changing the agent and the judge at the same time.
- Trusting an average. Open the rows that lost points.
- Testing a copy of the agent's prompt instead of the real node. Then you measure something that does not run in production.

**Try at home**

- Add an 11th example from a real question you know the answer to. Run the baseline again: the dataset gets a new version, and LangSmith records which version each experiment used.
- Try `MODEL=gpt-6-sol` in `.env` (stronger, about 20 times the price) and run `uv run python -m evals.policy_expert sol`. Is the improvement worth the price? Set it back afterwards.
- Write a fourth evaluator in plain code: `cites_expected_clauses`, the share of expected clause IDs that appear in the report's text.

---

## Learn more

- [LangSmith: evaluation concepts](https://docs.langchain.com/langsmith/evaluation-concepts): datasets, evaluators, experiments, offline versus online.
- [LangSmith: evaluation quickstart](https://docs.langchain.com/langsmith/evaluation-quickstart) and [evaluate an LLM application](https://docs.langchain.com/langsmith/evaluate-llm-application).
- [LangSmith: compare experiment results](https://docs.langchain.com/langsmith/compare-experiment-results).
- [openevals on GitHub](https://github.com/langchain-ai/openevals): the ready-made judges (correctness, RAG groundedness, helpfulness, retrieval relevance) and how to write your own.
- [LangSmith: LLM-as-a-judge](https://docs.langchain.com/langsmith/llm-as-judge).
- [Hamel Husain: Your AI product needs evals](https://hamel.dev/blog/posts/evals/) and [Eugene Yan: task-specific LLM evals that do and don't work](https://eugeneyan.com/writing/evals/).
- [Anthropic: Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents).
- [Judging LLM-as-a-judge (Zheng et al., 2023)](https://arxiv.org/abs/2306.05685): the research on how far a judge can be trusted.
