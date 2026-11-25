# Lab 4: Ship an agent to AgentCore (advanced)

> [!WARNING]
> **Advanced bonus lab.** Everything before this ran agents *locally* on your machine - the
> right dev loop. This lab shows the production story: the same Compliance agent, hosted on
> a managed **Amazon Bedrock AgentCore Runtime**.

**Estimated time: 30 minutes**, including the waits for CloudFormation while you create the
runtime: 10 minutes for the lab itself, plus 5 for the optional redeploy exercise.

This is the only part of the sample that creates AWS resources:

- an S3 bucket that holds the agent's deployment zip, which you create with the AWS CLI. New
  buckets block public access and encrypt objects by default.
- an IAM execution role the runtime assumes, created by the CloudFormation template
  [`infra/agentcore-compliance.yaml`](../infra/agentcore-compliance.yaml). The role can read
  only the deployment zip, write the runtime's logs and telemetry, and call Claude Sonnet 5.
- the AgentCore Runtime `marketing_engine_compliance`, created by the same template.

You pay for the runtime while it handles requests, plus the model calls it makes; see
[Amazon Bedrock AgentCore pricing](https://aws.amazon.com/bedrock/agentcore/pricing/). Step 7
deletes everything.

Your credentials need permission to create CloudFormation stacks, IAM roles and policies, S3
buckets and AgentCore runtimes, and to invoke the runtime. The commands use US West (Oregon);
to use another Region where AgentCore Runtime and Claude Sonnet 5 are offered, change
`AWS_REGION`.

## Learning objective

Agents are code; runtimes are packaging. In this engine every agent is a small Python class
behind one contract, so *where it runs* is a deployment decision, not an architecture
rewrite. You will deploy the Compliance agent to an AgentCore Runtime, invoke it from the
pipeline, compare the local and hosted versions of the same agent, and (optionally)
redeploy it after a code change.

## 1. Create the runtime

Run these from the repository root with the virtual environment active. First set the Region
and create the bucket for the deployment zip. Its name includes your account ID and Region,
so it's unique to you:

```bash
export AWS_REGION=us-west-2
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
CODE_BUCKET=marketing-engine-agentcore-$ACCOUNT_ID-$AWS_REGION
aws s3 mb "s3://$CODE_BUCKET"
```

Package the agent with its dependencies for AgentCore's Linux arm64 Python 3.13 runtime, and
upload the zip. `--expected-bucket-owner` makes the upload fail if the bucket belongs to
another account:

```bash
rm -rf .build/compliance .build/compliance.zip
uv pip install --python-platform aarch64-manylinux2014 --python-version 3.13 --only-binary=:all: --target .build/compliance -r agentcore/compliance/requirements.txt
cp agentcore/compliance/agent.py .build/compliance/
(cd .build/compliance && python -m zipfile -c ../compliance.zip .)
aws s3 cp .build/compliance.zip "s3://$CODE_BUCKET/compliance/deployment.zip" --expected-bucket-owner "$ACCOUNT_ID"
```

Deploy the stack. It creates the execution role and the runtime (a native
`AWS::BedrockAgentCore::Runtime` resource), and waits until the runtime is ready:

```bash
aws cloudformation deploy --stack-name marketing-engine-agentcore --template-file infra/agentcore-compliance.yaml --capabilities CAPABILITY_IAM --parameter-overrides CodeBucket="$CODE_BUCKET"
```

Finally, record the runtime's ARN where the engine looks for it:

```bash
RUNTIME_ARN=$(aws cloudformation describe-stacks --stack-name marketing-engine-agentcore --query "Stacks[0].Outputs[?OutputKey=='AgentCoreRuntimeArn'].OutputValue" --output text)
printf '{"compliance": "%s"}\n' "$RUNTIME_ARN" > .agentcore.json
cat .agentcore.json
```

That ARN is a managed, serverless agent host: per-session isolation, scale-to-zero, no
instances to patch. The engine's remote toggle reads this file to find it, on every run, so
`uvicorn` needs no restart. (`.agentcore.json` is in `.gitignore`; the environment variable
`AGENTCORE_COMPLIANCE_ARN` overrides it.)

## 2. Same agent, two wrappers

Open these two files side by side in your editor:

- `marketing_engine/agents/extras/compliance.py` - the **local** agent (PipelineAgent
  contract)
- `agentcore/compliance/agent.py` - the **hosted** agent (AgentCore Runtime contract)

The hosted file is a small self-contained package rather than an import of the local
class: the `BANNED_PHRASES` rules and the screening are a copy of the local agent's
(a test in the repo, `tests/test_agentcore.py`, fails if the two drift), and the model
refinement is a plain boto3 `converse` call so the deployment zip stays small. What
differs is the wrapper and the hosting:

| | Local (Lab 3 style) | AgentCore Runtime |
|---|---|---|
| Contract | `PipelineAgent.run(ctx)` | `@app.entrypoint def invoke(payload)` |
| Runs | in your `uvicorn` process | managed microVM per session |
| Scaling | one user | scale-to-zero to production traffic |
| Deploy | save the file | zip to S3 + `update-agent-runtime` |
| Best for | the dev loop you used in Labs 1 to 3 | production hosting |

## 3. Run the pipeline against the runtime

In the engine UI sidebar, under **Extra agents (Lab 3)**, check **Compliance** and pick
**agentcore** in its dropdown. Run the engine (any preset works - remember which one you
used, step 5 builds on it).

When the run finishes, open the new **Extras** tab in the results. The Compliance card
carries a violet **AgentCore Runtime** chip: that review happened *inside the managed
runtime*, not in your `uvicorn` process.

Terminal equivalent:

```bash
python run_engine.py --add-agent compliance:agentcore
```

The first remote call after a quiet spell is a cold start. In our October 2026 test runs it
took 20-25 seconds and later calls about 15 seconds, most of it the model review inside the
runtime; your timings can differ. The engine stays fallback-first: if the runtime were
missing or unreachable, the local deterministic screen answers, the chip disappears, and the
pipeline badge shows **fallback** with the reason. The run never stalls.

## 4. Peek inside the runtime

Every invocation leaves a trace in Amazon CloudWatch Logs, in a log group named after the
runtime ID (the last part of the ARN). Tail it:

```bash
RUNTIME_ID=$(python -c "import json; print(json.load(open('.agentcore.json'))['compliance'].rsplit('/', 1)[-1])")
aws logs tail "$(aws logs describe-log-groups --log-group-name-prefix "/aws/bedrock-agentcore/runtimes/${RUNTIME_ID}" --query 'logGroups[0].logGroupName' --output text)" --since 15m
```

You will see the runtime's start-up lines and one request per pipeline run that used the
**agentcore** option.

## 5. Optional: change it, ship it

You are going to make the hosted agent flag something it currently allows: your own brand
name. The Creative agent's copy mentions the brand (in the headline, the tagline or the
channel copy), and the rule screen checks all of them, so once you ban the name, the hosted
agent *must* produce a finding - a guaranteed, visible result.

**a.** In your editor, open `agentcore/compliance/agent.py` and find `BANNED_PHRASES`. Add
the brand you ran in step 3 to the `"_all"` list (matching is case-insensitive). For
VoltEdge:

```python
    "_all": ["guaranteed", "risk-free", "#1", "no.1", "voltedge"],
```

**b.** Ship the change to the runtime. The script packages `agent.py` with its arm64
dependencies, uploads the zip to the runtime's code bucket under the same key, and calls
`UpdateAgentRuntime`. Allow one to two minutes and wait for the `READY` line:

```bash
python scripts/deploy_agentcore.py compliance
```

```text
[deploy-agentcore] updating runtime marketing_engine_compliance
[deploy-agentcore] marketing_engine_compliance READY: arn:aws:bedrock-agentcore:...
```

**c.** Re-run the engine exactly like step 3: same preset, **Compliance** checked,
**agentcore** selected, **Run the engine**. (Terminal:
`python run_engine.py --add-agent compliance:agentcore`.)

**d.** Open the **Extras** tab. The Compliance card now reads **warn** with findings like
*contains restricted phrase 'voltedge'* on each piece of copy that mentions the brand -
flagged by code you shipped to a managed runtime a minute ago.

Why this is guaranteed to work: inside the hosted agent, the deterministic rule screen
ALWAYS runs; the model only deepens the review. A banned phrase can never slip through
because the model felt generous - the same "prompts request, validators enforce" principle
as the Media Buyer's budget constraints.

`python -m pytest -q` now fails `test_runtime_agent_module_matches_local_rules`, because the
hosted rules no longer match the local agent's. That's the drift check doing its job. Add
the same phrase to `BANNED_PHRASES` in `marketing_engine/agents/extras/compliance.py`, or
undo the edit.

One production footnote: CloudFormation created this runtime, and you just changed it
outside CloudFormation, so a drift detection on the stack would now report the runtime as
**drifted**. That is expected here (the stack still deletes cleanly); in production you
would ship the new zip through the pipeline that owns the stack instead.

## 6. Key points

- **One contract, many hosts.** The pipeline calls `invoke_agent_runtime` through the same
  agent interface it uses locally - swapping hosting changed zero pipeline code.
- **Code-based runtimes.** This deployment is a zip in S3 (`PYTHON_3_13`, an `agent.py`
  entrypoint) - no containers or image registries needed.
- **Fallback-first survives the network.** A remote agent adds a failure mode; the
  deterministic fallback absorbs it, same as every model call in this engine.
- **The pattern extends.** `scripts/deploy_agentcore.py` redeploys any agent folder under
  `agentcore/` to a runtime you created once (`infra/agentcore-compliance.yaml` shows how) -
  the pattern extends to all five engine agents in your own account. Copy the template for
  another agent, add its ARN to `.agentcore.json` under the folder's name, and the same loop
  redeploys it.
- **Where this goes next.** The
  [Guidance for Advertising Agents on AWS](https://docs.aws.amazon.com/solutions/advertising-agents-on-aws/)
  runs every one of its agents (four orchestrators plus 17+ specialists) on AgentCore
  Runtime (as container images rather than zips), adds AgentCore Memory for shared
  conversation context, and reads the same CloudWatch traces you tailed in step 4 through
  the AgentCore observability dashboard. Its
  [reference implementation](https://github.com/aws-solutions-library-samples/guidance-for-advertising-agents-on-aws)
  is the production version of what you just did with one agent.

## 7. Clean up

Delete the stack, then the bucket, then the local files:

```bash
export AWS_REGION=us-west-2
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
aws cloudformation delete-stack --stack-name marketing-engine-agentcore
aws cloudformation wait stack-delete-complete --stack-name marketing-engine-agentcore
aws s3 rb "s3://marketing-engine-agentcore-$ACCOUNT_ID-$AWS_REGION" --force
rm -f .agentcore.json
rm -rf .build
```

Deleting the stack removes the runtime and the execution role and policy; `aws s3 rb --force`
deletes the deployment zip and the bucket. If you redeployed the agent in step 5, the runtime
shows as drifted, which does not affect deletion. The runtime's CloudWatch log groups are
created by the runtime, not the stack, so they stay. They cost a few cents at most. List
them, then delete each one with `aws logs delete-log-group --log-group-name <name>` if you
want a completely clean account:

```bash
aws logs describe-log-groups --log-group-name-prefix /aws/bedrock-agentcore/runtimes/marketing_engine_compliance --query 'logGroups[].logGroupName' --output text
```

Next: the [wrap-up](wrap-up.md), or back to the [README](../README.md#guides).
