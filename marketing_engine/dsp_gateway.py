# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Connection to the DSP tools: an MCP server behind AgentCore Gateway.

The Activation agent never holds DSP credentials. It reaches the DSP through MCP
tools served by AgentCore Gateway (not deployed by this sample; see
docs/architecture.md); the Gateway is IAM-authorized, so every MCP request is
SigV4-signed with the engine's AWS credentials. The cropped creative image travels
by S3 reference: the engine uploads it to the creatives bucket and passes the s3://
URI to the tool.

Both endpoints are per account. Set them as environment variables or in
.engine-env (environment variables win):
  DSP_TOOLS_GATEWAY_URL   MCP endpoint of the gateway
  DSP_CREATIVES_BUCKET    bucket for cropped creatives
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import engine_env


def gateway_url() -> str | None:
    return engine_env("DSP_TOOLS_GATEWAY_URL")


def creatives_bucket() -> str | None:
    return engine_env("DSP_CREATIVES_BUCKET")


def configured() -> bool:
    return bool(gateway_url())


def _region(url: str) -> str:
    m = re.search(r"bedrock-agentcore\.([a-z0-9-]+)\.amazonaws\.com", url)
    return m.group(1) if m else "us-west-2"


def _sigv4_auth(region: str):
    """httpx.Auth that SigV4-signs each MCP request for the IAM-authorized gateway."""
    import boto3
    import httpx
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest

    session = boto3.Session()

    class GatewaySigV4(httpx.Auth):
        requires_request_body = True

        def auth_flow(self, request):
            # Sign only stable headers: proxies may rewrite the rest.
            headers = {"host": request.url.netloc.decode()}
            if "content-type" in request.headers:
                headers["content-type"] = request.headers["content-type"]
            aws_req = AWSRequest(method=request.method, url=str(request.url),
                                 data=request.content, headers=headers)
            SigV4Auth(session.get_credentials().get_frozen_credentials(),
                      "bedrock-agentcore", region).add_auth(aws_req)
            for k in ("Authorization", "X-Amz-Date", "X-Amz-Security-Token"):
                if k in aws_req.headers:
                    request.headers[k] = aws_req.headers[k]
            yield request

    return GatewaySigV4()


def mcp_client():
    """Strands MCP client for the DSP tools gateway (use as a context manager)."""
    from mcp.client.streamable_http import streamablehttp_client
    from strands.tools.mcp import MCPClient

    url = gateway_url()
    if not url:
        raise RuntimeError("DSP_TOOLS_GATEWAY_URL is not set (environment or .engine-env)")
    auth = _sigv4_auth(_region(url))
    return MCPClient(lambda: streamablehttp_client(url, auth=auth, timeout=150))


def tool_name(full: str) -> str:
    """The gateway exposes tools as '<target>___<tool>'; return '<tool>'."""
    return full.split("___", 1)[-1]


def parse_result(content) -> dict:
    """Tool result content blocks -> the Lambda's JSON dict ({} if not JSON)."""
    for block in content or []:
        text = block.get("text") if isinstance(block, dict) else None
        if text:
            try:
                data = json.loads(text)
            except ValueError:
                continue
            if isinstance(data, dict):
                return data
    return {}


def upload_creative(local_path: str, key: str) -> str:
    """Upload a cropped creative to the creatives bucket; return its s3:// URI."""
    import boto3

    bucket = creatives_bucket()
    if not bucket:
        raise RuntimeError("DSP_CREATIVES_BUCKET is not set (environment or .engine-env)")
    content_type = "image/jpeg" if Path(local_path).suffix.lower() in (".jpg", ".jpeg") else "image/png"
    boto3.client("s3").upload_file(local_path, bucket, key, ExtraArgs={"ContentType": content_type})
    return f"s3://{bucket}/{key}"


def stage_creative(image_path: str, aspect: str | None, run_id: str, version: int, *,
                   variant: dict | None = None, brand_name: str = "", brand_slug: str | None = None,
                   palette: list[str] | None = None, stamp: str | None = None) -> dict:
    """Turn the run image into the DSP creative file and upload it.

    With a `variant`, the finished ad unit is composed (copy, CTA, brand badge and an
    identifying tag baked in); without one the image is only cropped. The S3 object
    name carries the variant and version because the DSP's asset library shows that
    name, so a viewer can tell which creative is which:
      {run_id}/v{version}/creative-{run_id}_{angle}_v{version}_{w}x{h}.png
    Returns {s3_uri, width, height, path}.
    """
    from .creative_image import compose_for_dsp, crop_for_dsp, dsp_size_for

    if variant is not None:
        angle = str(variant.get("angle_id") or "variant").lower()
        w, h = dsp_size_for(aspect)
        label = str(variant.get("angle") or angle).upper()
        tag = f"{label} v{version}" + (f" {stamp}" if stamp else "")
        staged = compose_for_dsp(image_path, aspect, variant=variant, brand_name=brand_name,
                                 brand_slug=brand_slug, palette=palette, tag=tag,
                                 out_name=f"creative-{run_id}_{angle}_v{version}_{w}x{h}")
    else:
        staged = crop_for_dsp(image_path, aspect)
    if staged is None:
        raise RuntimeError("Pillow is not installed, so the image cannot be prepared")
    name = Path(staged["path"]).name
    uri = upload_creative(staged["path"], f"{run_id}/v{version}/{name}")
    return {"s3_uri": uri, "width": staged["width"], "height": staged["height"], "path": staged["path"]}
