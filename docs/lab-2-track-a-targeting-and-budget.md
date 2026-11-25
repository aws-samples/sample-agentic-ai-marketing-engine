# Lab 2, Track A: Targeting and budget

**Who this is for:** media planners and engineers who want to see exactly how
historical data and hard constraints steer an agent's allocation - and then change
both.

**Estimated time: 28 minutes.** In our test runs a full run took 60 to 120 seconds, so plan
on 4-5 experiment cycles. Every edit in sections 1 to 3 is in `marketing_engine/`, and the
engine reloads itself when you save, so the loop is: edit, save, click **Run the
engine**. Only the extension's part two touches the UI code, and that one needs a
build. If an edit goes wrong,
[start over with a clean copy](getting-started.md#7-start-over-with-a-clean-copy).

## 1. See how grounding works (5 minutes)

In your editor, open `marketing_engine/agents/planner.py`.

Find `build_prompt()`. Notice what's happening: computed statistics from 1,000
historical campaigns (via `store().segment_performance(...)`) are serialized straight
into the prompt. The model never sees raw CSV rows, and it's instructed to never
invent data. That's grounding in one sentence.

The same pattern drives the **Forecast** tab's per-channel expected revenue: after
the Analyst returns its scenarios, `AnalystAgent.validate()` computes each channel's
projected revenue as `budget × channel's historical avg ROAS` from the same data
store. Deterministic, consistent across model and fallback paths.

## 2. Experiment with constraints (8 minutes)

In the engine UI sidebar, untick **Launch on the DSP (inactive)** (each experiment is a
full pipeline run, and the experiments only need the plan), then run these three
experiments - same campaign, different rules - and read the **Guardrails** panel on the
Plan tab after each run:

1. **Loosen:** max channel share 40% → 80%. Where does the money concentrate? Why
   (check the Media Buyer's rationale)?
2. **Tighten:** min Video share → 40%. What gets sacrificed? Which guardrails row
   now shows the value sitting exactly on the limit?
3. **Squeeze:** budget → $25K, only 2 channels. Look at the **Planner's KPI
   targets** strip in the Plan tab's Audience section: the conversions target scales
   with the budget, while the ROAS target only moves if the top segment changes. (The
   Forecast tab's baseline ROAS is that same number.) If the max channel share is back
   at 40%, two channels cannot both stay under it (2 × 40% < 100%): the validator
   scales the split to sum to 100% and the Guardrails panel marks the rule that gave
   way with an amber `!`. A validator can only enforce rules that can hold at the same
   time.

> [!NOTE]
> The Media Buyer cannot break your constraints even if the model tries - as long as the
> constraints can hold at once. `MediaBuyerAgent.validate()` clamps every allocation in
> code: `fit_shares()` pins any channel the model pushed over its cap exactly at the cap,
> re-spreads the rest, and repeats until nothing moves ("water-filling"). Prompts request,
> validators enforce. Open `marketing_engine/agents/media_buyer.py` and read
> `fit_shares()` - it's about 25 lines - then look at the Guardrails panel on the Plan
> tab and you're seeing that code's output.

## 3. Change the agent's rules (10 minutes)

Now edit the Media Buyer itself: in your editor, open
`marketing_engine/agents/media_buyer.py`.

**Prompt-level.** In `system_prompt()`, the prompt is a sequence of string pieces
inside parentheses. Add one more piece as the last line before the closing `)`, so the
method reads:

```python
    def system_prompt(self) -> str:
        return (
            "You are the Media Buyer agent. You allocate a campaign budget across the "
            "selected channels using historical per-channel performance for the target "
            "segment, while STRICTLY respecting every constraint given. Return JSON with "
            'keys: "allocations" (list of {channel, share, budget_usd, rationale}), '
            '"reasoning" (how constraints and data shaped the split). Shares must sum to 1.0.'
            ' Prefer at most 3 channels; concentrate budget where lift is measurable.'
        )
```

(The leading space in the new piece matters: Python joins adjacent string pieces with
nothing in between.)

Save, re-run, and compare the donut chart and the bar list on the Plan tab with your
previous run. Did the model follow the preference? Expect the fourth channel to shrink
to a sliver rather than vanish: `validate()` gives every selected channel at least a 1%
weight, so "at most 3 channels" shows up as a near-1% slice. The constraints still hold
either way - that is the validator, not the prompt.

**Data-level.** In `build_prompt()`, the historical stats are filtered to the top
segment only. Blend the top two segments instead. Replace these two lines:

```python
        top_segment = ctx["planner"]["segments"][0]["age_group"]
        perf = store().channel_performance(brief.product_category, top_segment)
```

with:

```python
        top_segment, second_segment = (s["age_group"] for s in ctx["planner"]["segments"][:2])
        perf = store().channel_performance(brief.product_category, top_segment)
        second = {p["channel"]: p for p in store().channel_performance(brief.product_category, second_segment)}
        for p in perf:  # average each channel's ROAS across the two segments
            if p["channel"] in second:
                p["avg_roas"] = round((p["avg_roas"] + second[p["channel"]]["avg_roas"]) / 2, 2)
```

Save and re-run. The per-channel numbers in the prompt (and in the Media Buyer's
rationale) now reflect both segments; does the split shift?

Each rerun updates the Plan tab's media mix visualization, the guardrails checklist,
and the Analyst's per-channel projection on the Forecast tab. Watch how they move
together.

## Extension - add a brand-new constraint type (5 minutes)

Add `max_search_share`, a cap on the Search channel. Part one is the rule itself:
two files, three edits, then one run. It changes nothing you can see in the sidebar;
part two below puts it in the UI.

1. In `marketing_engine/brief.py`, add a field to `class Constraints`, under
   `require_retargeting`:

   ```python
       max_search_share: float = Field(0.25, ge=0.0, le=1.0)
   ```

2. In `marketing_engine/agents/media_buyer.py`, `build_prompt()`, tell the model.
   Replace the line

   ```python
               f"retargeting line item required: {cons.require_retargeting}.\n\n"
   ```

   with

   ```python
               f"retargeting line item required: {cons.require_retargeting}; "
               f"maximum Search share {cons.max_search_share:.0%}.\n\n"
   ```

3. In the same file, `validate()`, enforce it. Find the line that builds the
   per-channel ceilings:

   ```python
           caps = {ch: cons.max_channel_share for ch in allocs}
   ```

   and add, right under it:

   ```python
           if "Search" in caps:
               caps["Search"] = min(caps["Search"], cons.max_search_share)
   ```

   That is the whole rule: `fit_shares()` already knows how to pin a channel at its
   cap and re-spread the rest.

4. Save both files and run a campaign that includes Search (Lumina Skincare does).
   On the Plan tab, Search can no longer exceed 25%: when the model proposes more, it
   is pinned at exactly 25% and the other channels absorb the difference.

> [!NOTE]
> **Nothing changed in the sidebar, and the Guardrails panel still lists three rules.**
> That is expected. The sidebar's three controls are hand-written in
> `frontend/src/ConfigPanel.tsx`; nothing in the UI is generated from `Constraints`.
> Your rule is in force anyway, at its default of 25%: the rule lives in code, and the
> UI is just one way to set it. Part two gives it a slider and a Guardrails row.

### Part two - put it in the UI (5 minutes, one frontend build)

Three files under `frontend/src/`. The API already forwards any request field that
`Constraints` declares, so `api.py` needs no edit and no restart.

5. In `frontend/src/api.ts`, interface `RunRequest`, add a field under
   `require_retargeting: boolean;`:

   ```ts
     max_search_share: number;
   ```

6. In `frontend/src/ConfigPanel.tsx`, three edits:

   - **State.** Under the line `const [retargeting, setRetargeting] = useState(true);`
     add:

     ```ts
       const [maxSearch, setMaxSearch] = useState(0.25);
     ```

   - **Slider.** In the constraints box, right after the `<div>` that renders
     `Min Video share` (three lines; the last ends in `/></div>`), add:

     ```tsx
             <div><span className="text-xs text-slate-600">Max Search share: {(maxSearch * 100).toFixed(0)}%</span>
               <input type="range" min={0.05} max={1} step={0.05} value={maxSearch}
                 onChange={(e) => setMaxSearch(+e.target.value)} className="w-full accent-indigo-500" /></div>
     ```

   - **Request.** In the `onRun({ ... })` call near the bottom, after
     `require_retargeting: retargeting,` add:

     ```ts
                 max_search_share: maxSearch,
     ```

7. In `frontend/src/PlanTab.tsx`, function `Guardrails`, add a rule object to the
   `rules` array next to the existing three (before the `].filter(...)` line):

   ```ts
       {
         enabled: c.max_search_share != null && allocations.some((a) => a.channel === 'Search'),
         ok: (allocations.find((a) => a.channel === 'Search')?.share ?? 0) <= c.max_search_share + 1e-6,
         label: `Max Search share ≤ ${(c.max_search_share * 100).toFixed(0)}%`,
         detail: `Search at ${((allocations.find((a) => a.channel === 'Search')?.share ?? 0) * 100).toFixed(0)}%`,
       },
   ```

8. Build and run again. In your second terminal, from the repository root:

   ```bash
   cd frontend && npm run build
   ```

   In our test runs it took about a minute; it ends with a `dist/` summary, and a type error in one of
   your edits stops it with the file and line, and the UI keeps serving the old build
   until you fix it. Then **reload the UI tab and run the engine again**: a reload
   starts the page empty (runs live in the engine's memory, not in the browser), and
   the Guardrails panel only exists on a finished run. The constraints box now has a
   **Max Search share** slider; set it to 15%, run with Search in the channel set, and
   the Plan tab shows a fourth guardrail row: Search stays at or below 15%, whatever the
   model proposed.

The same shape works for any constraint: a `Field` in `Constraints`, a sentence in
the prompt, a clamp in `validate()`, and a control that sends the value. The model is
told; the validator decides.

**Done?** Head to [Lab 3 - Create your own agent](lab-3-add-an-agent.md), or try another
track.
