# Lab 2, Track B: Creative and brand

**Who this is for:** creatives and brand owners who want AI-generated assets that
actually follow brand rules - because the rules are *data*, not vibes.

**Estimated time: 28 minutes.** Copy regeneration takes a few seconds; in our test runs a
full regeneration with a new image took 5-8 seconds longer because Stability Stable
Diffusion 3.5 Large has to render the image. If an edit goes wrong,
[start over with a clean copy](getting-started.md#7-start-over-with-a-clean-copy).

## 1. Generate your baseline (5 minutes)

Image generation is on by default. If you ran Lab 1 you already have a baseline. Run
the engine for your chosen preset (leave **Generate image (Stable Diffusion 3.5
Large)** checked in the sidebar) and open the **Creative** tab.

You should see:

- A **Brand DNA** strip at the top with palette swatches, style and tone pills, hard
  rules from the brand guidelines, and a chip showing which channel the image is
  framed for (for example *"Framed for Social · 9:16"*).
- Three composite **ad cards** side by side. Each represents a distinct creative
  angle - **Aspirational**, **Rational**, **Playful** - with its own headline,
  tagline, and call to action. All three cards share the same image but overlay
  different copy. The first card, Aspirational, starts out selected because its copy is
  what the run sent to the (simulated) DSP; choosing the winner is still your job
  (step 4).
- A **Regenerate creative** knobs bar with structured pills for style and tone, and
  a checkbox to also regenerate the image.
- The image prompt and the Creative agent's rationale, both revealable at the bottom
  of the tab.

![The Creative tab for TrailPeak: the Brand DNA strip with palette, style, hard rules and a Framed for Social 9:16 chip, then three phone-framed ad cards on one generated lake image, each with its own headline and call to action; the first is marked selected](images/creative-tab.png)

The image aspect ratio is picked automatically based on the top-allocated channel:
9:16 in a phone frame for Social or Video, 16:9 in a TV frame for CTV, 16:9 in a
browser-chrome banner for Display, and 1:1 in a social feed card otherwise. Change
the channel mix on the sidebar and rerun; the framing follows.

## 2. Edit the brand guidelines - the Track B lever (10 minutes)

The Creative agent is grounded in a markdown file. In your editor, open
`data/brand_guidelines/lumina-skincare.md` (match the file to your chosen preset,
or edit `custom.md` for a custom campaign). The whole file is pasted into the
Creative agent's prompt under *BRAND GUIDELINES (must be followed exactly)*, and the
`Palette:` line and the `## Hard Rules` bullets are also parsed by code for the Brand
DNA strip.

Make three edits. After each one, save the file, then click **Run the engine**
(the brand file is read at run time, so no restart is needed) and open the Creative
tab:

1. **Palette swap.** The `Palette:` line is line 8 of `lumina-skincare.md`:
   `- Palette: soft lavender (#C8B6E2), warm cream (#FFF6E9), deep plum accent (#4B2E5A)`.
   - Replace the three hex codes with a bold new set, for example `#FF6B35`, `#F7F3E9`
     and `#1B263B`. Keep the six-digit `#RRGGBB` form: `parse_palette()` in
     `marketing_engine/agents/creative.py` picks the colors out of that one line with
     a regex, and the names around them are for the model.
   - Save, then click **Run the engine**. The file is re-read on every run, so there is
     nothing to restart.
   - When the run finishes, open the Creative tab. The Brand DNA swatches show the new
     set, and the ad cards follow: the text band uses the darkest color (with automatic
     contrast, white text on dark, black on light) and the call-to-action pill the most
     saturated one. Those two choices are made in the browser from the palette.
   - The copy and the image change too, because the whole file went into the prompt.
2. **Composition rule.** Change the `Composition:` line under *Visual Identity*. Today
   it keeps the product in the upper two-thirds so the card's text band never covers
   it; try *"product centered and filling the frame, dramatic shadow"* and compare the
   new image. (The deterministic fallback has its own fixed rule, `COMPOSITION_RULE`
   in `marketing_engine/agents/creative.py`; the model follows your file.)
3. **Voice rule.** Add a bullet under *Voice & Tone* such as *"Never use exclamation
   marks. Headlines must be questions."* Re-run. The copy on all three variant cards
   should obey.

> [!NOTE]
> Note what you just did: you governed AI creative output by editing a markdown file
> in git. That's brand governance as code - reviewable, versioned, enforceable.

## 3. Iterate with the structured knobs (5 minutes)

Under the three ad cards, use the **Regenerate creative** bar to iterate without
touching the sidebar:

- **Style** pills: minimalist, bold, premium, playful. Each style produces a distinct
  image aesthetic and shapes the feel of the copy: the style goes into the Creative
  agent's prompt as art direction.
- **Tone** pills: conversational, professional, urgent, inspirational. The tone becomes
  the tone of voice the copy is written in.
- **Also regenerate image (~5s)** checkbox: checked by default, so a style change
  visibly lands on the visual. The new picture is rendered from the image prompt of
  the card you have picked (section 4), so pick first, then regenerate. Uncheck it and
  only the copy regenerates - useful for fast tone-only iteration on a visual you like.

Every regeneration reruns the Creative agent for all three variants. The **Creative
reasoning** panel under the cards says what changed (style, tone; for example
*style minimalist -> bold*) and lists each variant's own reasoning, so you can read why a
headline came out the way it did.

If you run offline, or a model call fails, the deterministic fallback writes the copy
instead. It can't interpret a style, so it appends a fixed tail phrase per style to every
headline (*bold → "no compromise"*, *playful → "with a wink"*) and a fixed suffix per tone
to the tagline (*urgent → "Available now, before it's gone."*, *inspirational → "Rise to
the moment."*). You only see those phrases on fallback copy.

There is deliberately no free-text direction input on this bar. Every regeneration
uses structured, brand-safe controls.

Also check `marketing_engine/agents/creative.py`. `validate()` re-enforces the
no-faces rule in the negative prompt before every image is generated. Even if the
model forgets, the rule holds. Same pattern as Track A - prompts request, validators
enforce.

## 4. Choose a variant

The first card (Aspirational) arrives selected: it is the copy the run sent to the
simulated DSP. The pick is yours to change - the agent proposes, a human decides. Click
**Pick this variant** on the card whose angle fits the brief best. The selected card gets a
violet border and a small "selected" chip. Regenerating the creative keeps your pick and
rewrites each angle in place (and renders the new image from the picked card's prompt), so
compare the new set before you move on.

On a live DSP the pick matters downstream: **Update DSP creative** would compose the
selected variant's headline, tagline, call to action, and the brand mark onto the image,
send that file to the DSP and retire the previous creative. In this sample the button stays
disabled, because activation is simulated.

## Extension - localize for a second market

In the sidebar, under **Extra agents (Lab 3)**, check **Localization**, pick `ja-JP`
in the dropdown that appears next to it, and run the engine again (or via CLI:
`python run_engine.py --add-agent localization:ja-JP`). A sixth stage, Localization, runs
in the pipeline strip after Creative.

**Where to look: the Extras tab, not the Creative tab.** The three ad cards stay in the
source language; the agent does not rewrite them. Its work is the Localization card on the
new **Extras** tab of the results: the source variant and its `ja-JP` transcreation side by
side on the same image, palette and device frame, so the copy is the only thing that
differs; below them, imagery notes for the art director and a **show reasoning** expander
with the agent's own account of what it changed and why.

![The Localization card: the Aspirational ad on the left and its ja-JP transcreation on the right, on the same image and palette, with imagery notes for the art director and a show reasoning link](images/extras-localization.png)

The question is what changed beyond language. Expect a direct claim softened into a
suggestion, a seasonal reference, a call to action that invites rather than commands,
and composition notes (more negative space, gentler light) while the palette and the
no-faces rule stay exactly as the brand guidelines dictate. The agent is briefed to
transcreate, not translate, and the reasoning expander is where it argues the
difference.

If the right-hand copy starts with `[ja-JP]`, the model did not answer and the
deterministic fallback tagged the source copy instead; the expander says why.

**Done?** Head to [Lab 3 - Create your own agent](lab-3-add-an-agent.md), or try another
track.
