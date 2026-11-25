# Agentic AI marketing engine on Amazon Bedrock

You're a marketing team with campaign data, channel budgets, and performance history, but
planning is manual, creative is slow, and optimization is reactive. In this sample you'll run
an AI marketing engine that **plans, creates, activates, and optimizes** campaigns
autonomously, with human oversight where it matters. Then you'll open it up and re-wire the
part that matters most to *you*.

**Who this is for:** marketing technologists, developers, and solutions architects who want to
see how a multi-agent application is built and governed on Amazon Bedrock. No agent-framework
experience is needed; you'll read and edit small Python files and markdown, with every edit
spelled out step by step.

The engine runs on your machine against Amazon Bedrock in your own AWS account. It comes
from a builders' session at AWS re:Invent 2026; the [guides](#guides) in `docs/` take you
through the same labs at your own pace.

![The engine UI after a TrailPeak run: the sidebar with the campaign presets and settings, a pipeline strip with six agents marked MODEL followed by the simulated Activation stage, and the Plan tab with the Media Buyer's budget split, the guardrail checks and its reasoning](docs/images/plan-tab.png)

## The engine you'll build on

```mermaid
flowchart LR
    P[Planner] --> MB[Media Buyer]
    MB --> AN[Analyst]
    MB --> CR[Creative]
    AN --> ACT[Activation<br/>DSP API]
    CR --> ACT
    ACT --> OPT[Optimizer<br/>human-in-the-loop]
    OPT -->|weekly proposals| OPT
```

Six specialized agents built with the **[Strands Agents SDK](https://strandsagents.com)** on
**Amazon Bedrock**, grounded in 1,000 historical campaigns and your brand guidelines. Every
agent shows its reasoning. Every budget-moving decision waits for your approval. In
production these same agents deploy unchanged to **Amazon Bedrock AgentCore Runtime**; here
they run locally so you can edit them live.

The four preset brands (Lumina Skincare, TrailPeak, VoltEdge, City Lights Marathon), their
guidelines, and the campaign history are fictional and were generated for this sample. Any
resemblance to real brands is coincidental.

> [!NOTE]
> **Built to the AWS prescriptive guidance.** This sample is a one-hour slice of the
> [Guidance for Advertising Agents on AWS](https://docs.aws.amazon.com/solutions/advertising-agents-on-aws/),
> whose reference implementation runs four orchestrator agents and 17+ specialist agents on
> Amazon Bedrock AgentCore
> ([sample code on GitHub](https://github.com/aws-solutions-library-samples/guidance-for-advertising-agents-on-aws)).
> The engine you run here keeps the same building blocks, trimmed to what fits in an hour;
> the [Architecture guide](docs/architecture.md) maps one to the other.

## What you'll learn

By the end of the labs you will be able to:

- Run and explain a deterministic multi-agent pipeline built with Strands agents on Amazon
  Bedrock, and read each agent's reasoning
- Ground agent output in historical campaign data and brand guidelines, and enforce hard
  constraints in code rather than in prompts
- Configure optimization guardrails and a human approval gate for decisions that move budget
- Extend the pipeline with an agent you write, and ship the same agent to Amazon Bedrock
  AgentCore Runtime

## Four ideas to take home

1. **Agents mirror the real workflow.** Plan → Allocate → Create → Activate → Optimize, one
   specialized agent per stage. A deterministic pipeline, not a mystery orchestrator.
2. **Grounding beats generic.** Historical data and brand guidelines are injected into every
   prompt; change them and the outputs change.
3. **Human-in-the-loop where money moves.** The Optimizer proposes with reasoning; only your
   approval reallocates budget.
4. **Activation is just a tool call.** The Activation stage launches the plan on a
   demand-side platform (DSP) through a fixed set of tool calls: create the campaign and its
   ad group, upload the image, create the creative and associate it. In this sample those
   calls run against an in-process DSP simulation, so nothing is served or billed and no ad
   platform account is needed. Point the stage at another set of tools (a real DSP, an ad
   server, a retail media API) and nothing upstream changes.

## Architecture

```mermaid
flowchart LR
    U["Browser UI<br/>(React)"] --> API["FastAPI backend<br/>api.py"]
    CLI["run_engine.py<br/>run_optimizer.py"] --> P
    API --> P["Pipeline<br/>marketing_engine/"]
    D[("data/*.csv<br/>brand guidelines")] --> P
    P --> PL[Planner] --> MB[Media Buyer]
    MB --> AN[Analyst] & CR[Creative]
    AN & CR --> X["Extra agents<br/>(optional)"] --> ACT["Activation<br/>(simulated DSP)"]
    ACT -.-> OPT["Optimizer<br/>(you approve)"]
    PL & MB & AN & CR & OPT -.-> BR["Amazon Bedrock<br/>Claude Sonnet 5 · Claude Opus 5<br/>Nova 2 Lite · Stable Diffusion 3.5 Large"]
    X -.->|Lab 4| AC["Amazon Bedrock<br/>AgentCore Runtime"]
```

The UI and the CLI drive the same pipeline. Agents call Amazon Bedrock through the AWS SDK
default credential chain. Lab 4 moves one agent onto Amazon Bedrock AgentCore Runtime; it
is the only part of the sample that creates AWS resources. See
[docs/architecture.md](docs/architecture.md) for the agents, the request flow and how
grounding works.

## What's in the repo

| Path | What it is |
|---|---|
| `marketing_engine/` | The engine: pipeline, agents, model registry, data store, simulator |
| `marketing_engine/agents/extras/` | Optional agents found at run time (Compliance, Localization, yours in Lab 3) |
| `api.py`, `frontend/` | FastAPI backend and the React UI it serves (Vite, Tailwind) |
| `run_engine.py`, `run_optimizer.py` | Command-line versions of a run and of the Optimizer loop |
| `config/` | Campaign brief and Optimizer guardrails for the command line |
| `data/` | Synthetic campaign history (`*.csv`), brand guidelines (`brand_guidelines/*.md`) and brand marks |
| `agentcore/compliance/` | The Compliance agent packaged for AgentCore Runtime (Lab 4) |
| `infra/agentcore-compliance.yaml` | CloudFormation template for the Lab 4 runtime and its execution role |
| `scripts/` | Model access check, dataset generator, AgentCore redeploy |
| `tests/` | Offline tests; they need no AWS credentials |
| `docs/` | Getting started, architecture, the lab guides and troubleshooting |

## Prerequisites

- An AWS account and credentials the AWS CLI can use (`aws sts get-caller-identity` works).
- Access to four models in Amazon Bedrock in US West (Oregon), `us-west-2`: Anthropic Claude
  Sonnet 5, Anthropic Claude Opus 5, Amazon Nova 2 Lite and Stability AI Stable Diffusion 3.5
  Large. [Getting started](docs/getting-started.md#2-get-model-access) shows how to check and
  enable them.
- [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs Python 3.13
  for you. Python 3.13 with `venv` and `pip` also works.
- Node.js 22.12 or later (or 20.19 or later) with npm, for the UI.
- For Lab 4 only: permission to create CloudFormation stacks, IAM roles, S3 buckets and
  AgentCore runtimes.

Tested on macOS (Apple silicon) and Ubuntu 26.04 (arm64). On Windows, use WSL.

## Quick start

```bash
git clone https://github.com/aws-samples/sample-agentic-ai-marketing-engine.git
cd sample-agentic-ai-marketing-engine
uv venv --python 3.13 .venv
source .venv/bin/activate
uv pip install -r requirements.txt
python run_engine.py --offline
```

`--offline` runs the whole pipeline on the deterministic fallbacks, with no AWS calls. Then
check model access and run it for real:

```bash
aws sts get-caller-identity
python scripts/bedrock_access.py
python run_engine.py
```

Build and start the UI, then open <http://localhost:8080>:

```bash
cd frontend && npm ci && npm run build && cd ..
uvicorn api:app --port 8080 --reload --reload-dir marketing_engine
```

[Getting started](docs/getting-started.md) explains each step, what output to expect and
what to do when a step fails.

## Guides

The labs follow the original session. Do Lab 1 first, then go deep on one Lab 2 track. Labs 3
and 4 are advanced labs for after your track.

| Step | Guide | What you do | Time |
|---|---|---|---|
| Set up | [Getting started](docs/getting-started.md) | Install, get model access, first run, start the UI | 15 to 20 min |
| Read | [Architecture and functional flow](docs/architecture.md) | The agents, the AWS services, and what happens when you click Run | 5 min |
| Lab 1 | [Run the engine](docs/lab-1-run-the-engine.md) | Configure a campaign, watch the agents plan it, launch it | 15 min |
| Lab 2 | [Choose your track](docs/lab-2-choose-your-track.md) | Go deep on **one**: Targeting and budget · Creative and brand · Optimizer and human-in-the-loop | 28 min |
| Lab 2, Track A | [Targeting and budget](docs/lab-2-track-a-targeting-and-budget.md) | Change constraints, the Media Buyer's prompt and data, add a constraint | 28 min |
| Lab 2, Track B | [Creative and brand](docs/lab-2-track-b-creative-and-brand.md) | Govern creative with a markdown file, regenerate, localize | 28 min |
| Lab 2, Track C | [Optimizer and human-in-the-loop](docs/lab-2-track-c-optimizer.md) | Approve and reject proposals, tune the guardrails, add a rule | 28 min |
| Lab 3 | [Create your own agent](docs/lab-3-add-an-agent.md) | Create a new agent and watch it join the pipeline | 10 to 15 min |
| Lab 4 | [Ship an agent to AgentCore Runtime](docs/lab-4-agentcore-runtime.md) | Run Compliance on a managed AgentCore Runtime, then redeploy a change | 30 min |
| Wrap-up | [Wrap-up](docs/wrap-up.md) | Key takeaways and where to go next | 5 min |
| Reference | [The DSP API primer](docs/appendix-dsp-api-primer.md) | Background on the ad-tech terms the engine uses (appendix) | 10 min |

The times are planning estimates from the original session; yours depend on model latency.
In the session everyone picked one Lab 2 track. On your own you can do all three; if
you do, reset your edits between tracks (see
[Getting started](docs/getting-started.md#7-start-over-with-a-clean-copy)).

## Models and configuration

All model IDs live in one place, `MODELS` in [`marketing_engine/models.py`](marketing_engine/models.py).

| Role | Model | Model ID |
|---|---|---|
| Planner, Media Buyer, Analyst, Creative, extra agents | Anthropic Claude Sonnet 5 | `global.anthropic.claude-sonnet-5` |
| Optimizer explanations | Anthropic Claude Opus 5 | `global.anthropic.claude-opus-5` |
| Custom-topic data synthesis | Amazon Nova 2 Lite | `global.amazon.nova-2-lite-v1:0` |
| Creative image | Stability AI Stable Diffusion 3.5 Large | `stability.sd3-5-large-v1:0` |

The three text models are called through global cross-Region inference profiles, so a
request may be served from another AWS Region. The image model is called in the engine's
Region.

| Environment variable | Default | Effect |
|---|---|---|
| `ENGINE_REGION` | `us-west-2` | Region for Amazon Bedrock calls; it must offer all four models |
| `ENGINE_OFFLINE` | unset | Set to `1` to run the UI and API on the fallbacks, with no AWS calls |
| `AGENTCORE_COMPLIANCE_ARN` | unset | Runtime ARN for Lab 4; overrides `.agentcore.json` |
| `AWS_PROFILE` and the other AWS SDK variables | | Which credentials the engine uses |

To try another model, change its ID in `MODELS` and run `python scripts/bedrock_access.py`
to check that your account can call it. New models can need prompt changes; the
deterministic fallbacks keep the run going if a response doesn't parse.

## Costs

The engine itself runs locally. You pay for:

- **Amazon Bedrock model calls.** A run with a preset brand makes six Claude Sonnet 5 calls
  (one each for the Planner, Media Buyer and Analyst, three for the Creative agent's
  variants, plus a retry when a reply isn't valid JSON) and renders one image. Each extra
  agent adds one Claude Sonnet 5 call, a creative regeneration adds three (and an image if
  you ask for one), a custom topic adds one Nova 2 Lite call, and each Optimizer proposal
  adds one Claude Opus 5 call. See [Amazon Bedrock pricing](https://aws.amazon.com/bedrock/pricing/).
- **Lab 4 only:** the AgentCore Runtime while it handles requests, plus a small S3 object and
  CloudWatch logs. See [Amazon Bedrock AgentCore pricing](https://aws.amazon.com/bedrock/agentcore/pricing/).

`python run_engine.py --offline` and `ENGINE_OFFLINE=1` cost nothing.

## Clean up

Without Lab 4 there is nothing to remove in AWS. Stop `uvicorn` and delete the `out/`
folder if you want the generated images and results gone. If you did Lab 4, delete its
stack as described in
[Lab 4, step 7](docs/lab-4-agentcore-runtime.md#7-clean-up).

## Security

This is sample code, for non-production usage. You should work with your security and legal
teams to meet your organizational security, regulatory and compliance requirements before
deployment.

The UI and API have no authentication. `uvicorn` binds to `127.0.0.1` by default; keep it
that way, because anyone who can reach the port can start runs with your AWS credentials.
More in [SECURITY.md](SECURITY.md).

## Responsible AI

The engine generates plans, ad copy and images with foundation models, all called through
Amazon Bedrock. Treat everything it produces as a draft for a person to review.

- **People decide.** You pick the creative variant, and no budget moves until you approve an
  Optimizer proposal with a stated reason. Code, not the model, enforces the budget
  constraints, the brand's no-faces image rule and the Compliance agent's banned phrases.
- **Generated content can be wrong.** Copy can make claims you can't support, and images can
  resemble real people, places or brands. Review both before any use, and keep the Compliance
  agent's findings as a starting point, not legal advice.
- **Audience targeting needs care.** The Planner ranks audience segments by age group, from
  synthetic data. Many jurisdictions and ad platforms restrict targeting by age or other
  personal attributes, for example for housing, employment and credit ads. Check the rules
  that apply to you before you target real audiences.
- **No Amazon Bedrock Guardrails are configured.** For anything beyond a sample, add
  [Amazon Bedrock Guardrails](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails.html)
  for content filters, denied topics and sensitive information. The engine creates all of
  its model calls in `marketing_engine/models.py`, so that's where a guardrail goes; the
  hosted Compliance agent in Lab 4 makes its own call in `agentcore/compliance/agent.py`.
- **Model terms apply.** Your use of the models is subject to the
  [AWS Responsible AI Policy](https://aws.amazon.com/machine-learning/responsible-ai/policy/)
  and each model provider's terms in Amazon Bedrock.

## Going further

This sample keeps the pieces small so you can read and change them in a lab. The
[Guidance for Advertising Agents on AWS](https://docs.aws.amazon.com/solutions/advertising-agents-on-aws/)
([code on GitHub](https://github.com/aws-solutions-library-samples/guidance-for-advertising-agents-on-aws))
shows the larger shape: orchestrator agents calling many specialist agents, all on AgentCore
Runtime, grounded through an Amazon Bedrock knowledge base, with AgentCore Memory and
observability and a sign-in in front of the UI.
[docs/architecture.md](docs/architecture.md#how-this-maps-to-the-guidance-for-advertising-agents-on-aws)
maps one onto the other.

## Project commands

| Command | Purpose |
|---|---|
| `python run_engine.py --offline` | Full pipeline on the fallbacks; no AWS calls |
| `python run_engine.py` | Full pipeline on Amazon Bedrock, using `config/campaign.yaml` |
| `python run_engine.py --add-agent compliance --add-agent localization:ja-JP` | Add extra agents (Lab 3) |
| `python run_optimizer.py` | The weekly Optimizer loop with approve and reject in the terminal (Track C) |
| `python scripts/bedrock_access.py` | Check model access, create missing agreements, one test call per model |
| `python scripts/deploy_agentcore.py compliance` | Redeploy the Compliance agent to its runtime (Lab 4) |
| `python scripts/generate_data.py` | Regenerate the synthetic dataset (same output every time) |
| `python -m pytest -q` | Offline tests |
| `uvicorn api:app --port 8080 --reload --reload-dir marketing_engine` | The UI and API on <http://localhost:8080> |
| `cd frontend && npm run build` | Rebuild the UI after editing `frontend/src/` |

## Troubleshooting

See [docs/troubleshooting.md](docs/troubleshooting.md).

## Contributing

See [CONTRIBUTING](CONTRIBUTING.md) for more information.

## Security issue notifications

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications) for more information.

## License

This library is licensed under the MIT-0 License. See the [LICENSE](LICENSE) file.
Third-party notices are in [NOTICE](NOTICE).
