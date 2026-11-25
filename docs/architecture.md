# Architecture and functional flow

**Estimated time to read: 5 minutes.** This page maps the engine: the agents, the AWS
services behind them, and what happens when you click **Run the engine**. Skim it now, come
back after Lab 1 if you want to know *why* it works.

## The big picture

Six specialized agents run as a deterministic pipeline on your machine. They call Amazon
Bedrock for language and image models, a demand-side platform (DSP) to activate the campaign
(in this sample an in-process simulation of one) and, in Lab 4, Amazon Bedrock AgentCore
Runtime for the hosted Compliance agent. The engine's UI is a React single-page application
served by the same FastAPI backend that drives the pipeline; the command-line scripts call
the same pipeline directly.

```mermaid
flowchart LR
    subgraph Local["Your machine"]
        UI["React UI<br/>(browser)"] -->|"POST /api/run<br/>GET /api/run/{id}"| API["FastAPI<br/>api.py"]
        API --> PIPE["Pipeline<br/>marketing_engine/pipeline.py"]
        CLI["run_engine.py"] --> PIPE
        DATA[("data/*.csv<br/>brand guidelines")] --> PIPE
        PIPE --> SIM["Simulated DSP<br/>activation.py"]
    end
    subgraph AWS["Your AWS account"]
        BR["Amazon Bedrock<br/>Claude Sonnet 5 · Claude Opus 5<br/>Nova 2 Lite · Stable Diffusion 3.5 Large"]
        AC["Amazon Bedrock AgentCore Runtime<br/>Compliance agent (Lab 4)"]
    end
    PIPE -->|"Converse, InvokeModel"| BR
    PIPE -.->|"InvokeAgentRuntime (Lab 4)"| AC
    AC -.-> BR
```

> [!NOTE]
> **Simulated DSP, nothing served, no ad platform credentials.** The Activation stage goes
> through the calls a DSP needs to launch a campaign (create the campaign and its ad group,
> upload the image, create the creative, attach the ad experience, associate the creative)
> against an in-process simulation that returns deterministic ids. Nothing is served, nothing
> is billed, and you never need an ad platform account or a credential. Point the same stage
> at another set of tools and nothing upstream changes.

## The agents

Five agents that return structured JSON (Planner, Media Buyer, Analyst, Creative,
Optimizer) plus the Activation stage, which launches the plan through a fixed set of DSP
tool calls instead; in this sample they run against the DSP simulation. Each agent is a
small Python class with the same four methods, run in a fixed order because that is how a
marketing team works.

| Agent | Role | Bedrock model | Grounded on | Enforcement |
|---|---|---|---|---|
| **Planner** | Rank audience segments, set KPI targets | Claude Sonnet 5 | Historical category performance | JSON schema |
| **Media Buyer** | Split budget across channels under constraints | Claude Sonnet 5 | Channel performance for the top segment | Validator clamps to constraints |
| **Analyst** | Scenario forecast, risks, opportunities | Claude Sonnet 5 | Planner KPIs + Media Buyer allocation + historical ROAS | Validator attaches the forecast |
| **Creative** | Three copy variants + one image | Claude Sonnet 5 + Stable Diffusion 3.5 Large | Brand guidelines | Validator re-enforces brand rules |
| **Activation** (tool calls) | Launch the plan on the DSP | None with the simulated DSP (Claude Sonnet 5 in a tool-use loop when a live DSP is connected) | The brief, the Media Buyer's total, the picked creative | The DSP steps run in a fixed order against the in-process simulation. Any other ad platform is another set of tools |
| **Optimizer** (human-in-the-loop) | Weekly review, propose budget shifts | Claude Opus 5 | Simulated weekly performance + thresholds | Guardrails gate proposals; a human approves before anything moves |

**Optional add-ons:** *Compliance* screens copy for restricted claims and is the same
agent contract lifted onto Amazon Bedrock AgentCore Runtime in Lab 4. *Localization*
transcreates the top variant for a target market. Both live in
`marketing_engine/agents/extras/`, next to the agent you create in Lab 3.

**Data Synthesis** runs first, and only for a custom topic with no history. Nova 2 Lite
proposes category priors, and deterministic code expands them into data rows, so the
Planner is grounded the same way as for a preset brand.

## AWS services used in this sample

The engine runs on your machine and calls AWS with your own credentials. Lab 4 is the only
part of the sample that creates AWS resources.

**Amazon Bedrock** is the only foundation-model service the engine calls. Four models,
each with one job:

- **Anthropic Claude Sonnet 5** does every agent's reasoning: it reads the grounded
  prompt and returns a strict JSON object (the Activation agent uses it in a tool-use
  loop instead, when a live DSP is connected).
- **Anthropic Claude Opus 5** is used only by the Optimizer, where proposals move
  real budget and deeper reasoning is worth the latency.
- **Amazon Nova 2 Lite** synthesizes custom-topic data when you configure a category
  with no historical priors.
- **Stability Stable Diffusion 3.5 Large** renders the creative image; the aspect ratio
  follows the top allocated channel (9:16 for Social or Video, 16:9 for Display or CTV,
  1:1 otherwise). A DSP accepts only standard display sizes, so before an upload to a live
  DSP the engine crops that render to one (`DSP_SIZES` in
  `marketing_engine/creative_image.py`; the simulated DSP doesn't need the crop):

  | Rendered aspect | DSP creative size | What the crop trims |
  |---|---|---|
  | 9:16 (Social, Video) | 300 × 600 half page | a sliver from each side |
  | 1:1 (Search, Audio) | 300 × 250 medium rectangle | the bottom sixth |
  | 16:9 (Display, CTV) | 300 × 250 medium rectangle | the sides (no DSP size is close to 16:9) |

  The image is scaled to cover the target, then cropped keeping the top edge and the
  horizontal centre (the Creative agent composes the hero in the upper two-thirds and
  leaves the bottom third quiet), and re-encoded until it is under 200 KB.

The three text models are addressed through
[cross-region inference profiles](https://docs.aws.amazon.com/bedrock/latest/userguide/cross-region-inference.html),
which spread requests across Regions and keep the engine fast when many runs happen at
once, so a call may be served outside `us-west-2`.

**Amazon Bedrock AgentCore Runtime** (Lab 4) runs the Compliance agent in an isolated,
per-session microVM. The hosted agent is a small self-contained package
(`agentcore/compliance/agent.py`: the deterministic rules plus a plain boto3 call to
Claude for the refinement) rather than an import of the pipeline's
`PipelineAgent` class; the rules are a copy of the local agent's, and a test in the
repo (`tests/test_agentcore.py`) fails if the two drift apart.

**Amazon S3** (Lab 4) stores the zipped Compliance agent that AgentCore Runtime loads, in a
bucket you create for it.

**AWS CloudFormation** (Lab 4) deploys one stack, `infra/agentcore-compliance.yaml`: the
runtime's execution role and the AgentCore Runtime itself.

**AWS Identity and Access Management (IAM)** keeps that runtime tight: its execution role may
read only its deployment zip, write its logs and telemetry, and invoke the approved Claude
model. The engine itself uses whatever credentials the AWS SDK finds on your machine.

**Amazon CloudWatch Logs** records each AgentCore invocation. Lab 4 shows how to tail the
runtime logs live.

## Request flow: what happens when you click Run

1. The UI sends the brief, constraints, style, and tone to the FastAPI backend, which
   starts the pipeline in a background thread and returns a run id. For a custom topic,
   Data Synthesis creates the category's history first.
2. Planner returns segments and KPI targets.
3. Media Buyer returns channel allocations, clamped to your constraints.
4. Analyst and Creative run **in parallel**: scenarios, risks, and the per-channel
   forecast on one side; three copy variants on the other.
5. Any extra agents you ticked run in order, then Stable Diffusion 3.5 Large renders one
   image from the selected variant's image prompt.
6. The Activation stage goes through the DSP steps: create the campaign and its ad group,
   then, when the run has an image, upload the asset, create the creative, attach the ad
   experience and associate the creative. In this sample the in-process DSP simulation answers each step with a
   deterministic id, the campaign status is `SIMULATED`, and the ids come back to the UI.
   The DSP side is deliberately simple: one campaign, one **Display** ad group carrying
   the whole budget, one creative (the picked variant). The Media Buyer's per-channel
   split lives in the plan and the forecast, not as separate DSP line items; turning
   each channel into its own ad group is real DSP work and out of scope here.
7. The UI, polling every 800 milliseconds, streams each agent's reasoning into the
   "Agent thoughts" panel as its stage completes.
8. The Optimizer runs weekly during flight, proposes budget changes, and waits for
   human approval before anything moves.

## How grounding works

The models never see raw CSV rows. The engine computes aggregate statistics from the
historical data and inlines them as JSON in each prompt, which keeps prompts short,
deterministic, and cheap.

```mermaid
flowchart LR
    CSV1["data/campaigns.csv"] --> DS["DataStore<br/>(in-memory)"]
    CSV2["data/campaign_channels.csv"] --> DS
    MD["data/brand_guidelines/*.md"] -.->|Creative agent only| CR

    DS -->|category_stats| P
    DS -->|segment_performance| P
    DS -->|channel_performance| MB
    DS -->|channel_performance| AN

    P["Planner"] --> PROMPT1["prompt to Claude"]
    MB["Media Buyer"] --> PROMPT2["prompt to Claude"]
    AN["Analyst"] --> PROMPT3["prompt to Claude"]
    CR["Creative"] --> PROMPT4["prompt to Claude"]
```

`marketing_engine/data_store.py` returns Python dictionaries; each agent's `build_prompt()`
serializes the relevant slice into its prompt.

## Activation and the DSP

The Activation stage is where a plan becomes a campaign on a DSP. The engine has two ways to
run it:

- **Simulated (what this sample runs).** `SimulatedDSP` in `marketing_engine/activation.py`
  goes through the same steps a DSP needs and returns deterministic ids. Nothing leaves your
  machine. The Activation tab shows the steps and the status `SIMULATED`.
- **Live (not set up by this sample).** `marketing_engine/agents/activation.py` is a Strands
  agent whose only tools are three DSP tools, `search_product_categories`, `create_campaign`
  and `attach_display_creative`, reached over MCP through an Amazon Bedrock AgentCore
  Gateway (`marketing_engine/dsp_gateway.py`). The engine switches to it when
  `DSP_TOOLS_GATEWAY_URL` and `DSP_CREATIVES_BUCKET` are set in the environment or in
  `.engine-env`. You'd provide the gateway and the tool implementation for your DSP; the
  agent's prompt and `tests/test_creative_activation.py` show the contract the tools need to
  meet. The [DSP API primer](appendix-dsp-api-primer.md) explains the objects and calls
  such tools make.

Either way the upstream agents don't change, which is the point: activation is a tool call,
and another ad platform is another set of tools behind the same agent.

## What runs where

| Where | What runs there |
|---|---|
| Your browser tab | The React single-page application; all rendering is client-side. |
| Your machine | `uvicorn` with the FastAPI backend, the agent pipeline, the historical data, the brand guidelines, the built React assets and the DSP simulation. Run results live in memory; files go to `out/`. |
| Amazon Bedrock | Every language and image model call. |
| Amazon Bedrock AgentCore Runtime | The Compliance agent, only when Lab 4's remote option is selected. |

The engine reaches Amazon Bedrock and AgentCore Runtime over HTTPS with your credentials
through the standard AWS SDK credential chain; it stores no AWS keys, and `uvicorn` binds to
`127.0.0.1`. There is no VPC-scoped networking.

## How this maps to the Guidance for Advertising Agents on AWS

The [Guidance for Advertising Agents on AWS](https://docs.aws.amazon.com/solutions/advertising-agents-on-aws/)
and its [reference implementation on GitHub](https://github.com/aws-solutions-library-samples/guidance-for-advertising-agents-on-aws)
deploy four orchestrator agents (Media Planning, Campaign Optimization, Yield
Optimization, Inventory Optimization) that call 17+ specialist agents as Strands tools,
all on Amazon Bedrock AgentCore Runtime, grounded through an Amazon Bedrock Knowledge
Base, with AgentCore Memory and AgentCore observability in Amazon CloudWatch. This
sample is built from the same parts, sized for an hour of labs:

| Guidance component | In this sample | Why it differs |
|---|---|---|
| Orchestrator agents routing natural-language requests to specialists | A fixed, code-sequenced pipeline (Planner, Media Buyer, Analyst, Creative, Activation) | A deterministic sequence is inspectable and reproducible in a lab; orchestrators are the step up when requests vary |
| 17+ specialist agents invoked as Strands tools | Five Strands agents plus the extras folder (Compliance, Localization, yours in Lab 3) | Same specialist pattern, fewer of them; each agent is a `PipelineAgent` with one job |
| Amazon Bedrock Knowledge Base over campaign, audience, and brand-safety data in S3 | `DataStore` aggregates `data/*.csv` in memory; brand guidelines are markdown | Same grounding principle; a Knowledge Base is the path once the corpus outgrows a prompt |
| Every agent on Amazon Bedrock AgentCore Runtime (container images) | Agents run on your machine; Lab 4 lifts Compliance onto AgentCore Runtime as a code-based (zip) runtime | Local agents kept the edit-run loop under ten seconds in our test runs; Lab 4 proves the lift-and-shift |
| AgentCore Memory for shared conversation context | Per-run context object passed down the pipeline | Single-shot campaign planning does not need it; add it when you add an orchestrator |
| AgentCore observability in Amazon CloudWatch | Agent thoughts streamed in the UI; CloudWatch Logs tail in Lab 4 | Same signal, surfaced where you are looking |
| Chat UI on S3 + CloudFront behind Amazon Cognito | React UI served by FastAPI on `127.0.0.1`, with no sign-in | A local sample for one user; put authentication in front of any shared deployment |
| Amazon Nova Canvas for creative generation | Stability Stable Diffusion 3.5 Large via the Creative agent | Model choice; the Creative agent's prompt and brand validator are model-agnostic |
| Least-privilege IAM for service-to-service calls | Lab 4's execution role may read only its zip, write its logs and invoke the approved Claude model; the engine uses your own credentials | Same principle, applied to the one role this sample creates |
| Activation through advertising protocols (AdCP, AAMP, external A2A agents) | An Activation stage calling DSP tools: an in-process simulation here, MCP tools behind an Amazon Bedrock AgentCore Gateway when a live DSP is connected | Activation is a tool call; another DSP or ad platform is another set of tools behind the same agent contract |
| Campaign Optimization orchestrator returning recommendations in chat | Optimizer agent with guardrail-gated proposals and an explicit Approve / Reject gate | The gate is built in because the Optimizer may propose moving budget |

Deploy the Guidance in your own account to see the production shape of every pattern you
touch here.

## Design principles worth remembering

- **Deterministic pipeline, specialized agents.** Sequencing is fixed in code, not
  routed by a supervisor agent, so the flow is inspectable and reproducible.
- **Fallback-first.** Every agent has a deterministic answer computed without a model.
  If Bedrock throttles or is unreachable the pipeline still finishes, and the UI shows
  an amber `FALLBACK` badge instead of the green `MODEL` badge.
- **Prompts request, validators enforce.** The Media Buyer's `validate()` clamps
  allocations to your constraints; the Creative agent's `validate()` re-enforces the
  brand's no-faces rule in the negative image prompt. Prompts ask; code guarantees.
- **One contract, many hosts.** Every agent is a `PipelineAgent` subclass with the same
  four methods (`system_prompt`, `build_prompt`, `fallback`, `validate`). That is what
  lets a new agent be one Python file in a folder (Lab 3) and the same file run on
  AgentCore Runtime (Lab 4) with no pipeline changes.
- **Grounding beats generic.** Every prompt carries real numbers from `data/*.csv` or
  brand rules from `data/brand_guidelines/*.md`. Change the data, change the output.

Ready? Head to [Getting started](getting-started.md) if you haven't set up yet, then
[Lab 1 - Run the engine](lab-1-run-the-engine.md).
