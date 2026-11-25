# Security

If you discover a potential security issue in this project, notify AWS/Amazon Security
through the [vulnerability reporting page](https://aws.amazon.com/security/vulnerability-reporting/).
Do not create a public GitHub issue.

## Running the sample safely

This is sample code for learning and demonstration, not for production use. Before you
use any of it in your own environment, work with your security and legal teams to meet
your organization's security, regulatory and compliance requirements.

- **No authentication on the local UI and API.** `uvicorn` binds to `127.0.0.1` by
  default. Keep it that way: don't pass `--host 0.0.0.0` or expose the port through a
  tunnel or proxy, because anyone who reaches it can run the engine with your AWS
  credentials.
- **Credentials.** The engine uses the AWS SDK default credential chain. Don't put access
  keys in files inside this repository, and use credentials that can call only the
  models listed in the README.
- **Model access.** `scripts/bedrock_access.py` creates AWS Marketplace agreements for the
  Anthropic and Stability AI models when your account doesn't have them yet. Running it
  accepts those offers' terms for your account; review them first.
- **Lab 4.** You create an S3 bucket for the deployment zip, and
  `infra/agentcore-compliance.yaml` creates an IAM role and an Amazon Bedrock AgentCore
  Runtime. The role can read only the deployment zip, and only from a bucket in your
  account; it can also write its own logs and telemetry and call Claude Sonnet 5. Delete the
  stack and the bucket when you finish (see the Lab 4 guide).
- **Synthetic data only.** The brands and campaign history in `data/` are fictional. Don't
  load customer data or personal information into the engine.
