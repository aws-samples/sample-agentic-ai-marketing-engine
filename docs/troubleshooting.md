# Troubleshooting

Problems are grouped by where you meet them. The engine is fallback-first, so most model
problems show up as amber `FALLBACK` badges rather than errors; the badge's tooltip and the
agent's reasoning give the reason.

## Install

### `python3.13: command not found`

Use uv, which downloads Python 3.13 for you:

```bash
uv venv --python 3.13 .venv
source .venv/bin/activate
uv pip install -r requirements.txt
```

### `pip: command not found` after `uv venv`

A virtual environment that uv creates has no `pip`. Use `uv pip install -r requirements.txt`.

### `npm ci` or `npm run build` fails with an engine or syntax error

The UI's build tools need Node.js 22.12 or later, or 20.19 or later. Check with
`node --version` and upgrade if needed.

### The page at <http://localhost:8080> is blank or shows `{"detail":"Not Found"}`

The API serves the UI from `frontend/dist`, and it checks for that folder when it starts.
Build the UI (`cd frontend && npm ci && npm run build`), then stop `uvicorn` with Ctrl+C and
start it again.

### `address already in use` when starting `uvicorn`

Another process uses port 8080. Start the engine on another port, for example
`uvicorn api:app --port 8090 --reload --reload-dir marketing_engine`, and open that port.

## Model access

### Every agent shows FALLBACK

Run the access check, which tests each model with one small call and says what's wrong:

```bash
aws sts get-caller-identity
python scripts/bedrock_access.py
```

Common causes, by the reason it prints:

| Reason | Fix |
|---|---|
| `AccessDeniedException` | Your credentials can't call the model. Allow `bedrock:InvokeModel` on the four models (the inference profiles and the foundation models), or use another identity. |
| `agreement in ERROR` for a Claude model | Anthropic's one-time use case form hasn't been submitted for the account. Submit it from a Claude model in the Amazon Bedrock console's **Model catalog**, or with the `PutUseCaseForModelAccess` API, then rerun the script. |
| `still pending after 180s` | An AWS Marketplace agreement is still being processed. Wait a few minutes and rerun the script. |
| `not offered in this region` | Set `ENGINE_REGION` to a Region that offers all four models (the sample is tested in `us-west-2`). |
| `ExpiredToken` or `UnrecognizedClientException` | Your session credentials expired or aren't set. Refresh them (for example `aws sso login`) and restart `uvicorn` so it picks them up. |
| `ThrottlingException` | Your account hit a request quota. Wait and run again, or ask for a quota increase in Service Quotas. |

### Only some agents fall back

Hover the `FALLBACK` badge to read the reason:

- *Bedrock throttled the request*: a burst of calls hit a quota; run again.
- *output hit MAX_TOKENS*: the model's answer was cut off. Raise `MAX_TOKENS` in
  `marketing_engine/models.py`.
- *model returned unparseable JSON twice*: the model didn't return valid JSON on two tries.
  Run again; if it repeats after a prompt edit, check that the prompt still asks for the JSON
  keys the agent reads.

### No image on the Creative tab

The run completes without an image when Stable Diffusion 3.5 Large isn't available to you; the
terminal or the Creative tab says why. Run `python scripts/bedrock_access.py` and check the
`image` line. The model is called in the engine's Region (`ENGINE_REGION`, `us-west-2` by
default).

## Running the UI

### The UI says it lost contact with the engine

`uvicorn` restarts whenever you save a file under `marketing_engine/`, and a restart drops the
run in flight. Wait a few seconds and run again. If it keeps happening, look in the `uvicorn`
terminal for a Python error, usually from the edit you just saved.

### A new or edited extra agent doesn't appear in the sidebar

- Reload the browser tab: the sidebar reads the list when the page loads.
- The file must be in `marketing_engine/agents/extras/`, must not start with `_`, and its class
  must subclass `PipelineAgent` and set a unique `name`.
- Look in the `uvicorn` terminal for `[extras] skipping <file>:` (the file doesn't import) or
  `[extras] WARNING` (two files use the same `name`).

### A frontend edit has no effect

Run `npm run build` in `frontend/` and reload the browser tab. If the build fails, it prints the
file and line of the error, and the UI keeps serving the previous build until you fix it.

### Tests fail after the labs

Some lab edits deliberately change behavior that a test pins down. After all the labs, expect
exactly these failures:

| Test | Changed by |
|---|---|
| `test_media_buyer_clamp_lands_exactly_on_the_cap` | Track A extension (the Search cap) |
| `test_extras_discovery_registry` | Lab 3, while `budget_pacing.py` exists |
| `test_runtime_agent_module_matches_local_rules` | Lab 4, step 5 (the banned brand name) |

[Start over with a clean copy](getting-started.md#7-start-over-with-a-clean-copy) to get back
to a passing suite.

## Lab 4: AgentCore Runtime

### `aws s3 mb` fails with `BucketAlreadyExists`

Bucket names are global, and another account already has this one. Pick another name, for
example by adding a suffix to `CODE_BUCKET`, and use the same name in the upload and in
`--parameter-overrides CodeBucket=...`, and later in step 7's `aws s3 rb` command.

### `aws cloudformation deploy` fails

Look at the stack's events for the reason:

```bash
aws cloudformation describe-stack-events --stack-name marketing-engine-agentcore --max-items 10 --query 'StackEvents[].[LogicalResourceId,ResourceStatus,ResourceStatusReason]' --output table
```

- The runtime can't find its code: upload `.build/compliance.zip` to
  `s3://<CodeBucket>/compliance/deployment.zip` first (step 1), then deploy again with the
  same `CodeBucket`.
- AgentCore Runtime isn't offered in your Region: use one where it is, such as `us-west-2`.

### The Compliance card shows FALLBACK with *AgentCore runtime unavailable*

The reason follows the colon:

- *no compliance runtime recorded in .agentcore.json*: finish step 1 of Lab 4, or set
  `AGENTCORE_COMPLIANCE_ARN`.
- `AccessDeniedException`: your credentials need `bedrock-agentcore:InvokeAgentRuntime` on the
  runtime.
- `ResourceNotFoundException`: the ARN in `.agentcore.json` doesn't match a runtime, for example
  after you deleted the stack. Record the ARN again (step 1) or remove the file.

### `deploy_agentcore.py` says `uv not found`

Install uv ([instructions](https://docs.astral.sh/uv/getting-started/installation/)); the script
uses it to download the arm64 Linux wheels for the runtime.

## Still stuck?

Open an issue with the command you ran, the output, your operating system and the versions from
`python --version` and `node --version`. Remove account IDs, ARNs and credentials first.
