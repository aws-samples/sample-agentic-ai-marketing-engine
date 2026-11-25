# Getting started

This guide sets the engine up on your machine and points it at Amazon Bedrock in your own
AWS account. Nothing in this guide creates AWS resources; you pay only for the model calls
you make.

## Before you begin

You need:

- An AWS account, and credentials that the AWS CLI and the AWS SDK for Python can find:
  environment variables, `aws configure`, `aws configure sso`, or `AWS_PROFILE`. The engine
  uses the default credential chain, so whatever makes `aws sts get-caller-identity` work
  also works for the engine.
- [uv](https://docs.astral.sh/uv/getting-started/installation/). It downloads Python 3.13
  if your machine doesn't have it. If you'd rather use your own Python, see the note in
  step 1.
- Node.js 22.12 or later (or 20.19 or later) with npm, to build the UI. `node --version`
  shows what you have.
- Git.

The engine calls Amazon Bedrock in US West (Oregon), `us-west-2`, by default. Your
credentials need `bedrock:InvokeModel` on the four models in the
[README](../README.md#models-and-configuration); step 2 checks that for you.

## 1. Install

```bash
git clone https://github.com/aws-samples/sample-agentic-ai-marketing-engine.git
cd sample-agentic-ai-marketing-engine
uv venv --python 3.13 .venv
source .venv/bin/activate
uv pip install -r requirements.txt
```

Use `uv pip install`, not `pip install`: a virtual environment that uv creates has no `pip`
in it.

If you have Python 3.13 and prefer the standard tools, this does the same:

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Check the install without touching AWS. Both commands use the deterministic fallbacks
instead of models:

```bash
python run_engine.py --offline
python -m pytest -q
```

The first prints a campaign brief, one line per agent ending in `(fallback)`, a budget
allocation table, a creative, three forecast scenarios and an Activation panel that reads
`SIMULATED`. The second ends with `58 passed`.

The historical dataset in `data/*.csv` is already in the repository.
`python scripts/generate_data.py` rebuilds it, and produces the same files every time.

## 2. Get model access

Confirm which account and identity you're using:

```bash
aws sts get-caller-identity
```

Then run the access check:

```bash
python scripts/bedrock_access.py
```

For each of the four models it checks availability in the Region, then makes one small
test call through the engine's own code. When everything is in place the output ends like
this:

```text
  smoke test agent (global.anthropic.claude-sonnet-5): OK
  smoke test optimizer (global.anthropic.claude-opus-5): OK
  smoke test light (global.amazon.nova-2-lite-v1:0): OK
  smoke test image (stability.sd3-5-large-v1:0): OK
all models available and answering
```

Things the script does and doesn't do:

- **It can accept AWS Marketplace offers for you.** The Anthropic and Stability AI models are
  sold through AWS Marketplace. If your account has no agreement for one of them yet, the
  script creates it, which accepts that offer's terms for the account. Read the terms in the
  [Amazon Bedrock console](https://console.aws.amazon.com/bedrock/) model catalog first if
  that needs a sign-off in your organization. Creating an agreement needs AWS Marketplace
  permissions, which an administrator usually has.
- **It doesn't submit Anthropic's use case form.** Anthropic asks first-time customers to
  submit use case details once per account (or once for an AWS Organization). If the
  script reports `agreement in ERROR` for a Claude model, open the Amazon Bedrock console,
  choose a Claude model in the **Model catalog** and submit the form, or call the
  `PutUseCaseForModelAccess` API. Then run the script again. See
  [Access Amazon Bedrock foundation models](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html).
- **It never stops on a problem.** Each problem prints as a `WARN` line and the script goes
  on to the next model. An agent whose model doesn't answer uses its fallback, so the engine
  still runs; you just see `fallback` instead of `model` for that agent.

To use another Region, set `ENGINE_REGION` before running anything, and pick one that
offers all four models:

```bash
export ENGINE_REGION=us-east-1
python scripts/bedrock_access.py
```

## 3. Run the engine from the terminal

```bash
python run_engine.py
```

The run reads `config/campaign.yaml` (Lumina Skincare, $100,000 over eight weeks). Each
stage prints as it starts and finishes:

```text
Planner - audience analysis & KPI targets ...
   done in 27.43s (model)
Media Buyer - budget allocation under constraints ...
   done in 17.24s (model)
```

`(model)` means the answer came from Amazon Bedrock; `(fallback)` means the deterministic
backup answered. At the end you get the allocation table, the first creative variant, the
forecast and the simulated activation, and the full result is saved to `out/run-<time>.json`
with the image in `out/creative.png`. In our test runs in October 2026 a run took one to
two minutes; your timings depend on model latency.

Useful flags:

| Flag | Effect |
|---|---|
| `--reasoning` | Print every agent's reasoning at the end |
| `--no-images` | Skip the image (saves one Stable Diffusion 3.5 Large call) |
| `--no-activate` | Stop before the Activation stage |
| `--style bold --tone urgent` | Creative style and tone (see Track B) |
| `--add-agent compliance` | Add an extra agent (see Lab 3); repeat for more |

## 4. Build and start the UI

```bash
cd frontend
npm ci
npm run build
cd ..
uvicorn api:app --port 8080 --reload --reload-dir marketing_engine
```

Open <http://localhost:8080>. Leave this terminal open: it is the engine's log, and the labs
refer to it. Use a second terminal for everything else.

> [!WARNING]
> **Keep the engine on your machine.** The engine UI has no login, so anyone who can reach
> its port can use your engine, with your AWS credentials. `uvicorn` binds to `127.0.0.1` by
> default; don't add `--host 0.0.0.0`, and don't share the port through a tunnel.

To try the UI without AWS calls, start it with `ENGINE_OFFLINE=1` instead:

```bash
ENGINE_OFFLINE=1 uvicorn api:app --port 8080 --reload --reload-dir marketing_engine
```

Port 8080 taken? Use `--port 8090` and open that port instead.

## 5. How the engine stays in sync with your edits

The engine's API **reloads itself whenever you save a file under `marketing_engine/`** (that
is what `--reload --reload-dir marketing_engine` does), so every edit in Labs 2 to 4 is live
on your next click of **Run the engine**. Two rules that save you a confused minute:

- **Save before you run.** The reload happens on save; a run that starts before the reload
  finishes uses the old code.
- **Do not edit while a run is in progress.** A reload drops the run that is in flight; the
  UI tells you so, and you simply run again.

Files outside `marketing_engine/` reach the engine in other ways:

| You edit | What to do next |
|---|---|
| Anything under `marketing_engine/` | Save. `uvicorn` restarts the API by itself (watch the log) and your next run uses the new code. |
| A brand guideline in `data/brand_guidelines/` | Nothing. The file is read on every run. |
| A new file in `marketing_engine/agents/extras/` | Reload the browser tab so the sidebar lists it. |
| `frontend/src/` | Run `npm run build` in `frontend/`, then reload the browser tab. |
| `api.py` | Stop `uvicorn` with Ctrl+C and start it again. |

A browser reload starts the page empty, because runs live in the engine's memory. Run the
engine again after a reload.

<details>
<summary>If the UI shows a connection error or "lost contact with the engine"</summary>

The API is probably still restarting after a save - wait ten seconds and run again. If it
stays down, look at the `uvicorn` terminal: it is the engine's live log, and the error is at
the bottom. Then stop `uvicorn` with Ctrl+C and start it again with the command from step 4.

</details>

## 6. Command line or UI

Everything in the labs works in the UI. The terminal versions cover the same pipeline with a
lighter output:

- `python run_engine.py` reads the brief from `config/campaign.yaml` (preset or custom brand,
  budget, flight, channels, constraints) and prints the plan, the first creative variant,
  the forecast and the activation.
- `python run_optimizer.py` runs the weekly Optimizer loop and asks you to approve or reject
  each proposal; its guardrails are in `config/optimizer.yaml`.

The three creative variants side by side, the image preview, the what-if sliders and the
Extras tab are UI-only.

## 7. Start over with a clean copy

If an edit breaks the engine and you want a clean slate: your clone is a git repository, and
every lab edit is in a file Git tracks, so the reset is one command:

```bash
git restore marketing_engine/ data/ config/ frontend/src/ agentcore/ && git status --short
```

This restores every file the labs edit; `git status` should then print only the files you
created yourself (they start with `??`), such as a new agent in
`marketing_engine/agents/extras/`. Those are left alone - delete them by hand if you want them
gone. If you rebuilt the UI after a frontend edit, run `npm run build` in `frontend/` again
after the restore.

**That's it.** You have a working agentic marketing engine. Now make it yours.

## Next

- [Architecture](architecture.md): what each agent does and what happens when you click Run.
- [Lab 1: Run the engine](lab-1-run-the-engine.md).
- [Troubleshooting](troubleshooting.md) if a step above didn't work.
