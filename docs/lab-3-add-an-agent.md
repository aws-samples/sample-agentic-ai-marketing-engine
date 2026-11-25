# Lab 3: Create your own agent (advanced)

> [!WARNING]
> **Advanced stretch goal.** Attempt this after finishing your track.

**Estimated time: 5 minutes** for the command that creates the agent; allow 10-15 if you
also read the contract and make the agent your own.

## Learning objective

Extend a multi-agent pipeline with an agent you create yourself, and understand why a
consistent agent contract makes that safe and predictable.

## 1. Warm up: run a pre-built extra agent (1 minute)

In the engine UI sidebar under **Extra agents (Lab 3)**, check **Compliance** and run the
engine. Watch a sixth agent appear in the pipeline and a new **Extras** tab appear in the
results, holding its findings card. That list of agents is not hardcoded - it is
discovered from a folder. You are about to put a new file in that folder.

![The Extras tab after a TrailPeak run with Compliance: a Compliance: warn card listing findings, each quoting a line of ad copy, saying why it's an unverifiable claim and suggesting a rewrite](images/extras-compliance.png)

## 2. Create your agent (2 minutes)

In a second terminal, from the repository root:

```bash
cp marketing_engine/agents/extras/_template.py marketing_engine/agents/extras/budget_pacing.py
```

The engine scans that folder on every request, so it finds the new file without a
restart. Now **reload the engine UI browser tab**. Look at the sidebar: **Budget Pacing**
is now listed under Extra agents.

That is the entire integration. No registration file, no imports to edit, nothing to
restart yourself.

One rule: the sidebar entry comes from the class's `name` attribute
(`name = "budget_pacing"` in the template), not from the file name, and names must be
unique. If you copy the template a second time, change `name` as well as the file name;
otherwise the later file (alphabetically) silently replaces the earlier one, and the
terminal running `uvicorn` prints an `[extras] WARNING` naming both files.

## 3. Run it (2 minutes)

Check **Budget Pacing** and run the engine. You should see:

- a **Budget Pacing** stage appear in the pipeline strip, after Creative and before
  Activation
- its output card on the **Extras** tab: the weekly spend (one number per week), a pacing
  risk rating, notes, and a reasoning expander

From the terminal, the same agent runs with:

```bash
python run_engine.py --add-agent budget_pacing
```

## 4. Make it yours (5+ minutes)

In your editor, open `marketing_engine/agents/extras/budget_pacing.py`.

Edit the two prompts (`system_prompt` and `build_prompt`), save, and run again. **Edits
take effect on the next run** - the engine reloads when you save, so there is no restart
step.

Some directions to take it:

- change the pacing model: front-load launch weeks at +25%, or model a mid-flight burst
- turn it into a different agent entirely: A/B test variant proposer, competitor
  positioning checker, spend anomaly detector
- add a `validate()` method so the model's weekly numbers always sum to the campaign
  budget, whatever it returned (the Media Buyer does exactly this with channel shares).
  Paste this into the class, below `fallback()`:

  ```python
      def validate(self, output: dict, ctx: dict) -> dict:
          brief = ctx["brief"]
          weeks = brief.duration_weeks
          weekly = [max(float(w), 0.0) for w in output.get("weekly_spend_usd", [])][:weeks]
          weekly += [0.0] * (weeks - len(weekly))             # right length, always
          total = sum(weekly) or 1.0
          scale = brief.total_budget_usd / total               # rescale to the real budget
          output["weekly_spend_usd"] = [round(w * scale, 2) for w in weekly]
          return output
  ```

  Save, run again, and add up the weekly numbers on the Extras card: they now equal the
  budget exactly, model or fallback. Prompts request, validators enforce.

## Key points - why this works

**The contract is the integration.** Every agent in this engine, core or extra, implements
the same four methods on `PipelineAgent` (`marketing_engine/agents/base.py`):

| Method | Job | Who calls it |
|---|---|---|
| `system_prompt()` | who the agent is + the exact JSON shape it must return | the model call |
| `build_prompt(ctx)` | the grounded, per-run prompt; `ctx` carries the brief and every upstream agent's output | the model call |
| `fallback(ctx)` | a deterministic answer computed without a model | on model failure, and in offline mode |
| `validate(output, ctx)` | hard business rules applied to whatever comes back | always, model or fallback |

Because the pipeline only depends on this contract, "integrating" a new agent is just
instantiating it - which is why discovery can be a folder scan (`extras/__init__.py`,
about 30 lines: `pkgutil` iterates the folder, imports each module, and registers every
`PipelineAgent` subclass it finds).

**Fallback-first keeps the run alive.** Your agent works even when Bedrock throttles, and
the run is never blocked by your experiment. Notice the engine also survives a *broken*
agent file: syntax errors are caught at discovery and the file is skipped (check the
terminal running `uvicorn` if your agent does not appear: it prints a line that starts with
`[extras] skipping budget_pacing:` followed by the error).

**Order and data flow are explicit.** Extra agents run sequentially after the parallel
Analyst/Creative step and before Activation, and they read upstream outputs from `ctx`
rather than talking to each other - the same deterministic-pipeline decision that shapes
the whole engine.

**The same contract deploys to production.** These classes run locally so you can edit
them live; the same agent logic deploys to Amazon Bedrock AgentCore Runtime as a managed
runtime, with the pipeline calling it over HTTP instead of in-process. That is not a slide
claim - it is [Lab 4](lab-4-agentcore-runtime.md), where you put the Compliance agent's
rules on a runtime in your account (as a small self-contained package, with a test keeping
it in step with the local class).

**This is the specialist-agent pattern from the AWS Guidance.** In the
[Guidance for Advertising Agents on AWS](https://docs.aws.amazon.com/solutions/advertising-agents-on-aws/),
orchestrator agents call 17+ specialist agents as Strands tools, and each specialist's
behavior is an instruction file in an `agent-instructions-library` folder that the
deployment loads at start-up. Your `extras/` folder is the single-file version of that
library: one class per specialist, discovered by convention, invoked by the pipeline.
Adding an orchestrator that picks specialists at run time is the step from here to the
Guidance.

To remove your agent, delete `marketing_engine/agents/extras/budget_pacing.py` and reload
the UI tab.

**Done?** Go on to [Lab 4 - Ship an agent to AgentCore](lab-4-agentcore-runtime.md) - or
skip ahead to the [wrap-up](wrap-up.md).
