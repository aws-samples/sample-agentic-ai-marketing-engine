// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

// Thin API client for the engine backend (api.py).

export interface RunRequest {
  preset: string;
  brand_name?: string;
  product_category?: string;
  description?: string;
  objective: string;
  total_budget_usd: number;
  duration_weeks: number;
  channels: string[];
  max_channel_share: number;
  min_video_share: number;
  require_retargeting: boolean;
  style: string;
  tone: string;
  direction: string;
  generate_image: boolean;
  activate: boolean; // false: stop after the agents, no DSP launch (constraint experiments)
  extras: string[]; // extra-agent specs, e.g. ["compliance", "localization:ja-JP"]
}

export interface ExtraAgent {
  id: string;
  label: string;
  description: string;
  options: string[] | null;
}

export interface StageEvent {
  stage: string;
  status: 'started' | 'done';
  source?: string;
  duration_s?: number;
  reasoning?: string;                          // per-stage reasoning for streaming UI
  fallback_reason?: string;                    // set when source === 'fallback'
  detail?: Record<string, string>;             // dsp:* steps and the activation summary
  ts: number;
}

export interface AgentResult {
  output: Record<string, any>;
  source: string;
  duration_s: number;
  reasoning: string;
  fallback_reason?: string;
}

/** One creative angle (Aspirational / Rational / Playful). */
export interface Variant {
  angle: string;
  angle_id: string;
  headline: string;
  tagline: string;
  channel_copy: Record<string, string>;
  cta: string;
  image_prompt: string;
  image_negative_prompt: string;
  reasoning: string;
}

/** Shape of the Creative agent's output (extended for variants + device frame). */
export interface CreativeOutput {
  headline: string;
  tagline: string;
  channel_copy: Record<string, string>;
  cta: string;
  image_prompt: string;
  image_negative_prompt: string;
  variants: Variant[];
  selected_variant: number;
  image_aspect: string;         // "9:16" | "1:1" | "16:9"
  channel_context: string;      // "phone" | "tv" | "banner" | "feed"
  top_channel: string;
  palette: string[];            // hex codes from brand guidelines
  hard_rules: string[];         // bullet-list rules from brand guidelines
  style: string;
  tone: string;
  reasoning: string;
}

export interface Activation {
  dsp_campaign_id: string;
  status: string;
  steps: Record<string, string>[];
  mode: 'simulated' | 'live';  // live: Activation agent -> DSP tools (AgentCore Gateway)
  ad_group_id?: string;        // live DSP only
  creative_id?: string;
  image_version?: number;      // run image version the DSP creative uses; -1 = none
  creative_variant?: string;   // angle id of the variant baked into the DSP creative
  creative_name?: string;      // the name the DSP console shows for that creative
  reasoning?: string;          // set by the update endpoint (Activation agent's summary)
}

export interface RunState {
  status: 'running' | 'done' | 'error';
  stages: StageEvent[];
  result?: {
    brief: Record<string, any>;
    agents: Record<string, AgentResult>;
    activation: Activation | null;
    duration_s: number;
    image_error?: string;
  };
  has_image: boolean;
  image_version?: number;
  error?: string;
}

export interface RegenCreativeRequest {
  style: string;
  tone: string;
  direction: string;
  regenerate_image: boolean;
  selected_variant: number; // the picked card: its new image prompt renders the new image
}

export type DecisionReasonCode =
  | 'performance_below_forecast'
  | 'destination_outperforming'
  | 'budget_shift_too_large'
  | 'insufficient_evidence'
  | 'risk_of_waiting';

export interface SimAllocation {
  channel: string;
  budget_usd: number;
}

export interface SimResult {
  projected_roas: number;
  projected_revenue_usd: number;
  delta_vs_forecast_pct: number;
  weeks: number;
  allocations: { channel: string; budget_usd: number; share: number }[];
  by_channel: { channel: string; budget_usd: number; total_revenue_usd: number; avg_roas: number }[];
}

// Errors carry the API's `detail` message when there is one (FastAPI's HTTPException
// body), so a panel can say what went wrong instead of just "API 400".
const json = async (r: Response) => {
  if (!r.ok) {
    const detail = (await r.json().catch(() => null))?.detail;
    throw new Error(detail ? String(detail) : `API ${r.status}`);
  }
  return r.json();
};

export const api = {
  presets: () => fetch('/api/presets').then(json),
  extras: () => fetch('/api/extras').then(json) as Promise<ExtraAgent[]>,
  startRun: (req: RunRequest) =>
    fetch('/api/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    }).then(json) as Promise<{ run_id: string }>,
  runStatus: (id: string) => fetch(`/api/run/${id}`).then(json) as Promise<RunState>,
  regenCreative: (runId: string, req: RegenCreativeRequest) =>
    fetch(`/api/run/${runId}/regen/creative`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    }).then(json) as Promise<{
      creative: AgentResult; has_image: boolean; image_version: number; image_error?: string | null;
    }>,
  updateActivation: (runId: string, selectedVariant: number) =>
    fetch(`/api/run/${runId}/activation/update`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ selected_variant: selectedVariant }),
    }).then(json) as Promise<Activation>,
  optimizerStart: (body: Record<string, unknown>) =>
    fetch('/api/optimizer/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }).then(json) as Promise<{ session_id: string; weeks: number }>,
  optimizerState: (sid: string) => fetch(`/api/optimizer/${sid}`).then(json),
  optimizerDecision: (
    sid: string,
    decision: 'approve' | 'reject',
    reasonCode?: DecisionReasonCode,
  ) =>
    fetch(`/api/optimizer/${sid}/decision`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decision, reason_code: reasonCode }),
    }).then(json),
  optimizerSimulate: (sid: string, allocations: SimAllocation[]) =>
    fetch(`/api/optimizer/${sid}/simulate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ allocations }),
    }).then(json) as Promise<SimResult>,
};
