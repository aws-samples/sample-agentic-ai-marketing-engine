# Lab 2, Track C: Optimizer and human-in-the-loop

**Who this is for:** anyone deciding how much autonomy to give an agent that moves
real money. The answer is a design decision, and you are about to make it several
times.

**Estimated time: 28 minutes.** Each simulated week runs in seconds; you'll go through
several campaigns' worth. Run the engine first (Lab 1) with the default **8-week**
flight: the Optimizer needs a few weeks for a trend to become a decision.

## How it works

Your campaign is live. Every week, performance data arrives and the Optimizer agent
compares actual against forecast per channel. Its **guardrails are mathematical**: a
proposal only exists when a channel misses forecast by more than your trigger
threshold. The model (Claude Opus 5) then explains the proposal and flags a risk. **Only
your approval moves budget**, and every decision needs a stated reason, because
"approved" without a why is not oversight.

```mermaid
flowchart LR
    W["weekly performance"] --> G{"guardrails<br/>triggered?"}
    G -- no --> W
    G -- yes --> P["proposal + reasoning"]
    P --> H{"you + a reason"}
    H -- approve --> A["budget reallocated"]
    H -- reject --> W
    A --> W
```

The weekly numbers come from `PerformanceSimulator` in `marketing_engine/simulator.py`. It's
seeded from the campaign, so the same campaign produces the same weeks every time, and one
channel slowly loses performance to ad fatigue.

## 1. Run your first optimization cycle (10 minutes)

**Open the Optimizer.** With a finished run on screen, the header gains a two-button
toggle at the top right: **Campaign** (the results tabs you have been using) and
**Optimizer (Track C)**. Click the second one. The toggle only exists once a run has
completed, so if you do not see it, run the engine first.

**Set the dial.** The first card is the Optimizer's guardrails: the budget-shift
trigger (how far a channel must miss forecast before a shift is even proposed), the
pause trigger (the miss that puts a channel's pause on the table), the maximum
proposals per week, and the optimization focus. Keep the defaults for now (shift
20%, pause 50%, one proposal, balanced) and press **Start simulation**. The same
button later reads **Restart simulation**, and the weekly results appear below it.

**Read the output.** Each week is a card: a table of forecast versus actual per
channel with the Δ% and ROAS, then either a quiet "No guardrail triggered, advance to
next week" button or, when a threshold is breached, an amber proposal with the
agent's reasoning, a **Choose a reason** list, and Approve and Reject.

Step through the weeks:

- Week 1 usually passes quietly: one channel is a little under forecast, but not
  enough to trip a guardrail. Click **No guardrail triggered, advance to next week**.
- One channel is quietly dying of ad fatigue. Watch its Δ% worsen week over week in
  the performance table.
- When the proposal appears, **read the reasoning before deciding**. The Approve and
  Reject buttons stay disabled until you pick a reason from the **Choose a reason**
  list (for example *Performance is sufficiently below forecast* or *There is not
  enough evidence yet*). Pick one and approve.
- Next week's table shows the reallocation visibly changing the trajectory. Your
  decision and its reason now appear in the list above the week's table, for example
  *week 2: approved: shift $963.34 Display → Video* with the reason under it - that is
  the audit trail a real marketing team would want.

![The Optimizer view: the what-if sliders and projection, the decision list with week 1 passed and week 2's approved shift with its reason, and the week 3 table with a proposal to pause Display, the Optimizer's reasoning, a Choose a reason list and disabled Approve and Reject buttons](images/optimizer-proposal.png)

Now press **Restart simulation** and **reject everything** (the decision list resets with
the simulation). Compare the final weeks. That difference is the cost of ignoring
your agent - and the value of it asking first.

## 2. Try the what-if simulator (5 minutes)

In the **What if you moved the budget?** card above the weekly performance table, drag any
channel's budget slider. The **Projected revenue** tile on the right updates within a
fraction of a second, along with the projected ROAS and the per-channel breakdown. This is
a deterministic forecast; no model calls, no waiting.

Try these:

- **Shift** everything from the fatigued channel to the highest-performing one. Is
  the projected revenue higher than the Optimizer's proposal alone would achieve?
- **Zero out** a channel entirely. The sliders are independent, so the money does not
  move anywhere by itself: the proposed total drops and so does the projected revenue.
  Now add that budget back onto the best channel and compare - the gap between the two
  projections is what that channel was worth.
- Hit **reset** to return to the baseline whenever you want.

The what-if simulator uses the same `PerformanceSimulator` class the Optimizer uses
internally (`marketing_engine/simulator.py`); it just runs against a scratch copy so
your explorations don't affect the actual weekly log.

## 3. Aggressive vs conservative (5 minutes)

Restart the simulation twice more with the Optimizer's own triggers set differently:

| Setting | Shift trigger | What to expect |
|---|---|---|
| Aggressive | 5-10% | proposals almost every week - is the agent optimizing or thrashing? |
| Conservative | 40%+ | near silence - how much loss accumulates before it speaks? |

There is no *right* threshold - there's a risk posture. You just configured agent
autonomy as a dial, not a debate.

## 4. Change the rule, not the prompt (8 minutes)

In your editor, open `marketing_engine/agents/optimizer.py` and read `propose()`. The
design decision worth stealing: `propose()` decides **whether** with arithmetic; the model
only explains **why**. An agent that moves money should never hallucinate its own
triggers.

Now add a rule of your own: **never propose moving less than $500 a week**, because a
tiny shift is not worth a human's attention. In `propose()`, find the line that
computes the amount:

```python
                amount = round((p.forecast_usd - p.actual_usd) / max(self.hint_roas(perf), 1.0), 2)
```

and add these two lines directly after it, at the same indentation:

```python
                if amount < 500:
                    continue  # below the attention threshold: not worth a human's time
```

Save the file (the engine reloads). To see the rule bite, run the engine again with
the budget slider at **$10K**, open the Optimizer view and **Start simulation**: the
week-2 budget shift, worth only a few tens of dollars at that budget, now passes
silently as *No guardrail triggered*, while the week-3 **pause** proposal (which has no
amount) still arrives. Run again at $250K and the week-2 shift is back. (At $100K it
depends on the Media Buyer's split: with a small share on the fatigued channel, the
week-2 shift can fall under $500 too.) You changed what the agent is allowed to bring to a
human, in code, in two lines.

## Extension - max proposals and focus

Set max proposals per week to 3 and switch focus to `roas` versus `cpa`. Does the
explanation change how you'd brief a stakeholder? The CLI version prints
chat-ready notes and asks you to approve or reject each proposal; its guardrails are in
`config/optimizer.yaml`. From the repository root, with the virtual environment active:

```bash
python run_optimizer.py
```

Add `--auto approve` or `--auto reject` to run it without prompts.

**Done?** Head to [Lab 3 - Create your own agent](lab-3-add-an-agent.md), or try another
track.
