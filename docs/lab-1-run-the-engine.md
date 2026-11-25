# Lab 1: Run the engine

**Estimated time: 15 minutes.** Do this lab first; the others build on it. In our October
2026 test runs a full pipeline run took 60 to 120 seconds; yours can vary with model load.
Most of your time goes to reading what the agents *thought*, which is the point.

Before you start, complete [Getting started](getting-started.md) and have the UI open at
<http://localhost:8080>.

## Learning objectives

1. Configure a campaign brief and constraints that the agents must respect.
2. Watch a deterministic multi-agent pipeline execute, with sequential and parallel stages.
3. Read agent reasoning as it streams, and trace outputs back to the historical data.
4. See how the Activation stage turns the plan into a campaign on a demand-side platform
   (DSP) through a fixed set of tool calls.

## 1. Choose your campaign

In the **engine UI sidebar**, pick a campaign preset:

| Preset | Scenario |
|---|---|
| Lumina Skincare | Clean-formula brand building awareness with Gen Z |
| TrailPeak | Outdoor apparel launch - paddle-board gear and backpacks |
| VoltEdge | Pro gaming headset launching for Q4 holiday |
| City Lights Marathon | Multi-geo night marathon series |
| Custom | Describe your own - the engine generates matching context data |

The presets ground the agents in a synthetic but consistent history of 1,000 campaigns.
A **Custom** topic has no history, so the engine synthesizes one first: a
**Data Synthesis** stage appears before the Planner, where the light model
(Amazon Nova 2 Lite) proposes category priors and deterministic code expands
them into data rows. Same grounding pattern, generated on demand.

The brands, their guidelines and the campaign history are fictional.

Prefer the terminal? `run_engine.py` runs the same pipeline from `config/campaign.yaml`
(preset or custom brief, budget, duration, channels, constraints) and prints a
lightweight summary: the plan, the first creative variant, the forecast, the
activation steps, and - with `--reasoning` - each agent's reasoning at the end. Style,
tone and the image are flags rather than YAML keys (`--style bold --tone urgent`,
`--no-images`, `--no-activate`); the three variants side by side, the image preview and
the Optimizer loop are UI-only. From the repository root, with the virtual environment
active:

```bash
python run_engine.py --reasoning
```

## 2. Set budget and constraints

Set a budget between $10K and $500K, pick a flight duration (keep the default 8 weeks
if you plan to do Track C: the Optimizer needs a few weeks of data before it has a
proposal to make), and choose 2-5 channels. Under **Constraints** in the sidebar, set the
hard rules the Media Buyer cannot break:

- maximum share for any single channel (default 40%)
- minimum Video share (default 20%)
- required retargeting line item

These are enforced in code, not just in prompts - you'll see the enforcement
visualized on the Plan tab.

Leave **Generate image (Stable Diffusion 3.5 Large)** checked (the default): the creative
image is half the demo, and in our test runs it added only 5-8 seconds. Leave **Launch on
the DSP (inactive)** checked too, so the run ends with the Activation stage; Track A
unticks it for quick constraint experiments.

## 3. Run it and watch the agents think

Hit **Run the engine** and watch the pipeline strip at the top. Each agent card
turns from gray to indigo (running) to green (done). While an agent is running,
the **Agent thoughts** panel below the pipeline strip shows a short "thinking"
cue for that agent. When the agent finishes, its reasoning is revealed with a
typewriter animation so you can read it as it lands.

![The UI during a run: Planner and Media Buyer are green with MODEL badges, Analyst and Creative are indigo while they run, and the Agent thoughts panel shows the Planner's and Media Buyer's reasoning with thinking cues for the other two](images/pipeline-running.png)

Each finished stage shows a small badge:

- **`MODEL`** (green) - the answer came from Claude Sonnet 5 on Amazon Bedrock.
- **`FALLBACK`** (amber) - the deterministic backup produced the answer without a
  model call. Hover the badge (or open the agent's reasoning) to see **why**: a
  throttled call, a model not yet available in the account, or an output that hit
  the token budget. One fallback is a hiccup; if every agent falls back, run
  `python scripts/bedrock_access.py` (see
  [Troubleshooting](troubleshooting.md#every-agent-shows-fallback)). The engine never
  stalls on a model problem.

## 4. Read the Plan tab

When the pipeline finishes, the **Plan** tab opens automatically. It has two sections.

**Media mix** shows how the Media Buyer split your budget:

- A donut chart on the left uses a fixed color per channel (Social indigo, Video
  violet, Search cyan, Display sky, Audio emerald, CTV amber) so the same channel
  is the same color on every tab and every run.
- A bar list on the right gives the exact share, dollar amount, one-line rationale,
  and derived weekly burn per channel.
- A **Guardrails** panel below the chart shows each constraint from the sidebar
  with a green check and the actual measured value. This is `MediaBuyerAgent.validate()`
  in visual form.
- The Media Buyer's rationale sits below, always visible, with a small chip
  showing `model` or `fallback` and the wall-clock duration.

**Audience** shows the Planner's segment ranking as a hero card for the primary
segment plus smaller thumbnails for the second and third, then the Planner's **KPI
targets** (target ROAS, CTR and conversions, set from the top segment's history; the
Analyst's forecast is anchored on that ROAS). The Planner's rationale sits at the
bottom with the same source chip.

![The Plan tab: a donut chart and bar list of the channel split, a Guardrails panel with three green checks, and the Media Buyer's rationale](images/plan-tab.png)

Answer for yourself before moving on:

- Which audience segment did the Planner rank first, and **which historical numbers**
  did the rationale cite?
- Did the Media Buyer respect the 40% cap? The Guardrails panel makes this a one-line
  check.

> [!NOTE]
> The allocation isn't arbitrary: in the historical data, younger audiences convert on
> Social and Video, older ones on Search and CTV. The Planner *discovered* that from
> the data - check the rationale for the ROAS figures.

## 5. Open the Creative tab

Three composite ad cards render side by side, each representing a distinct creative
angle: **Aspirational**, **Rational**, and **Playful**. All three cards share the same
generated image (one model call per run) but overlay different headlines, taglines,
and calls to action. The first card, Aspirational, starts out selected
(**Selected for activation**); **Pick this variant** on another card changes the
selection.

![The Creative tab for TrailPeak: the Brand DNA strip with palette, style, hard rules and a Framed for Social 9:16 chip, then three phone-framed ad cards on one generated lake image, each with its own headline and call to action; the first is marked selected](images/creative-tab.png)

The image is framed for whichever channel got the largest allocation:

- Social or Video winning → 9:16 portrait inside a phone frame
- CTV winning → 16:9 landscape inside a TV frame
- Display winning → 16:9 inside a browser-chrome banner
- Otherwise → 1:1 inside a social feed card

Above the three cards, the **Brand DNA** strip shows the palette swatches and hard
rules parsed from the brand guidelines markdown file. Everything the Creative agent
does is grounded in that file - Track B shows you how to change it.

Below the cards, structured knobs let you regenerate just the creative. **Regenerate
creative** reruns the Creative agent for all three variants with the new style and
tone; with **also regenerate image** ticked, the new picture is rendered from the image
prompt of the card you have picked (Aspirational until you pick another). The
**Creative reasoning** panel then says what changed and lists each variant's own
reasoning. The rest of the pipeline stays put: the plan, the forecast and the campaign
on the DSP are untouched.

The **Update DSP creative** button under the cards stays disabled in this sample. On a live
DSP it would bake the picked variant's headline, tagline, call to action and brand mark into
the image and swap the campaign's creative; this sample's DSP is simulated (step 7).

## 6. Open the Forecast tab

The Forecast tab shows what the Analyst expects to happen if you launch this plan.

- A **scenario range band** at the top spans pessimistic to optimistic, with the base
  scenario marked in the middle. Revenue and ROAS labels sit above each endpoint.
- **Expected revenue by channel** is a bar list showing each channel's projected
  revenue, computed as the channel's budget multiplied by its own historical average
  ROAS. This is the "which channel is carrying the plan" view.
- A **How this forecast is built** line spells out the anchor and the spread: the
  numbers are grounded in your historical data, not produced by a trained forecasting
  model. Scenario spreads are heuristic bands around the baseline.
- The Analyst's rationale sits at the bottom with its own model/fallback source chip.

A second card lists **Risks** (amber) and **Opportunities** (emerald) side by side,
one line each.

## 7. Launch on the DSP

Open the **Activation** tab. Activation is the last stage of the run: after the Analyst
and Creative finished (they run in parallel), any extra agents ran and the image was
rendered, the Activation stage launched the plan on a demand-side platform (DSP): one
campaign, one ad group carrying the whole budget and one creative.

In this sample the DSP is simulated in-process. The tab shows the campaign id with its
status, `SIMULATED`, then one row per step with an `OK` status and the id it returned:

`create-campaign, create-ad-group, upload-asset, create-creative, ad-experience, associate`

The last four steps appear only when the run has an image. One campaign, one Display ad
group carrying the whole budget, one creative: the Media Buyer's per-channel split is the
plan and the forecast, not a set of DSP line items.

![The Activation tab: a campaign id with the status SIMULATED, six steps from create-campaign to associate each marked OK with an id, and a caption saying the steps ran against the in-process DSP simulation](images/activation-tab.png)

The caption under the list names what answered: the in-process DSP simulation. Nothing
left your machine: each id is a hash of the brief (and, for the creative steps, of the
headline), so the same brief gives the same campaign id every time.

The pipeline doesn't know which DSP it talks to: any DSP, ad server, or retail media API is
another set of tools behind the same Activation stage, and the agents upstream never
change. **Activation is just a tool call.** Curious what such tools do on the wire? The
[DSP API primer](appendix-dsp-api-primer.md) walks through a typical DSP API, and
[Architecture](architecture.md#activation-and-the-dsp) describes the live path the engine
already contains.

## Checkpoint

You've run the engine end-to-end and can explain *why* it allocated the way it did.
Now pick your deep-dive: [Lab 2 - Choose your track](lab-2-choose-your-track.md).
