# Wrap-up

In these labs you ran a multi-agent marketing engine end-to-end, launched a campaign through
a DSP API (simulated in this sample), and re-wired the part of it you'd own in real life.

## The four ideas, one more time

1. **Agents mirror the real workflow** - Planner → Media Buyer → (Analyst ∥ Creative) →
   Activation → Optimizer. Deterministic pipeline, specialized agents, visible reasoning.
2. **Grounding beats generic** - historical stats and brand guidelines were injected into
   every prompt. You changed a markdown file and the creative obeyed.
3. **Human-in-the-loop where money moves** - guardrails decided *whether*, the model
   explained *why*, and only you decided *yes*.
4. **Activation is just a tool call** - the Activation stage launched the campaign on a DSP
   through a fixed set of tool calls, here against an in-process DSP simulation; any other
   ad platform API is another set of tools behind the same stage, and the agents upstream
   never change.

## Take it further

- **This repository:** the full engine, the Lab 4 CloudFormation template, and these
  guides. `infra/agentcore-compliance.yaml` plus `scripts/deploy_agentcore.py` give you the
  create-once, redeploy-often loop for every agent in your own account (Lab 4 pattern).
  When you're done, [clean up](../README.md#clean-up).
- [Guidance for Advertising Agents on AWS](https://docs.aws.amazon.com/solutions/advertising-agents-on-aws/)
  and its [reference implementation on GitHub](https://github.com/aws-solutions-library-samples/guidance-for-advertising-agents-on-aws) -
  the AWS prescriptive guidance this sample is cut from: orchestrator plus specialist agents
  on AgentCore Runtime, Knowledge Base grounding, AgentCore Memory and observability,
  Cognito-secured UI. Deploy it in your account to see the production shape of every pattern
  you touched here (see
  [Architecture](architecture.md#how-this-maps-to-the-guidance-for-advertising-agents-on-aws)
  for the mapping)
- [Strands Agents SDK](https://strandsagents.com) - the agent framework you used
- [Amazon Bedrock cross-region inference](https://docs.aws.amazon.com/bedrock/latest/userguide/cross-region-inference.html) -
  how the engine gets throughput at scale
- Your DSP's API documentation - the worked example behind Activation; the same pattern fits
  any DSP or ad platform with an API. The [DSP API primer](appendix-dsp-api-primer.md)
  explains a typical DSP API's account types, authentication, and object model
- [Amazon Bedrock AgentCore](https://aws.amazon.com/bedrock/agentcore/) - deploy these
  agents as managed runtimes for production
