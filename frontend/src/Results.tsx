// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import {
  Brain, Database, Globe, Loader2, Palette, Puzzle, Rocket, Shield, TrendingUp, UploadCloud, Wallet,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { AdCard } from './AdCard';
import { AgentThoughts } from './AgentThoughts';
import { BrandDNA } from './BrandDNA';
import { ForecastTab } from './ForecastTab';
import { PlanTab } from './PlanTab';
import { RegenBar } from './RegenBar';
import { TypeWriter } from './TypeWriter';
import { api } from './api';
import type { Activation, AgentResult, CreativeOutput, RunState, Variant } from './api';

// Agents with their own tab or tile. Activation is an agent trace since the live DSP
// tools landed, so it must not fall through to the Extras tab as a raw JSON card.
const CORE = new Set(['planner', 'media_buyer', 'analyst', 'creative', 'activation']);

const Reasoning = ({ text, source, reason }: { text: string; source: string; reason?: string }) => {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-3 rounded-lg bg-slate-50">
      <button onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-1.5 px-3 py-2 text-left text-xs font-semibold text-slate-500">
        <Brain size={13} /> {open ? 'hide' : 'show'} reasoning <span className="text-slate-400">({source})</span>
      </button>
      {open && <p className="whitespace-pre-wrap px-3 pb-3 text-sm text-slate-700">{text}</p>}
      {open && source === 'fallback' && reason && (
        <p className="px-3 pb-3 text-xs text-amber-700">why fallback: {reason}</p>
      )}
    </div>
  );
};

/** What the Localization card needs from the run to render its before/after ads. */
interface CreativeContext {
  creative: CreativeOutput;
  brand: string;
  imageSrc: string | null;
  imageError?: string;
}

/** Generic card for any extra agent, including user-created ones (Lab 3). */
const ExtraAgentCard = ({ name, agent, context }: { name: string; agent: AgentResult; context?: CreativeContext }) => {
  const out = agent.output;
  const title = name.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
  if (name === 'data_synthesis') {
    return (
      <div className="card-hover accent-indigo rounded-xl bg-white p-4 shadow-sm">
        <h3 className="flex items-center gap-1.5 font-semibold"><Database size={16} /> Data Synthesis</h3>
        <p className="mt-1 text-sm text-slate-600">
          {out.campaigns_added} synthetic campaigns generated for <b>{out.category}</b>
          {out.anchor ? ` (model unavailable: anchored on nearest preset "${out.anchor}")` : ''}.
        </p>
        <p className="mt-2 text-xs text-slate-400">
          Custom topics have no preset history: the light model proposes category priors
          (schema-validated), then deterministic code expands them into data rows.
        </p>
        <Reasoning text={agent.reasoning} source={agent.source} reason={agent.fallback_reason} />
      </div>
    );
  }
  if (name === 'compliance') {
    return (
      <div className={`card-hover rounded-xl bg-white p-4 shadow-sm ${out.status === 'pass' ? 'accent-emerald' : 'accent-amber'}`}>
        <h3 className="flex items-center gap-1.5 font-semibold">
          <Shield size={16} /> Compliance: {out.status}
          {out.runtime === 'agentcore' && (
            <span className="ml-1 rounded-full bg-violet-100 px-2 py-0.5 text-[10px] font-bold uppercase text-violet-700">
              AgentCore Runtime
            </span>
          )}
        </h3>
        {(out.findings ?? []).map((f: any, i: number) => (
          <div key={i} className="mt-2 rounded-lg bg-amber-50 p-2 text-xs">
            <div className="font-medium">{f.issue}</div>
            <div className="text-slate-500">"{f.text}" &rarr; {f.suggestion}</div>
          </div>
        ))}
        <Reasoning text={agent.reasoning} source={agent.source} reason={agent.fallback_reason} />
      </div>
    );
  }
  if (name === 'localization') {
    // The agent transcreates the variant the pipeline activates (the first one), so
    // that is the "before" card: same image, same palette and frame, only the copy
    // differs. Without a creative context (shouldn't happen) fall back to text only.
    const source = context?.creative.variants?.[0];
    const localized: Variant | null = source
      ? {
          ...source,
          angle: `${out.market} transcreation`,
          angle_id: `localization-${out.market}`,
          headline: out.headline ?? source.headline,
          tagline: out.tagline ?? source.tagline,
          cta: out.cta ?? source.cta,
          channel_copy: out.channel_copy ?? source.channel_copy,
        }
      : null;
    return (
      <div className="card-hover accent-indigo rounded-xl bg-white p-4 shadow-sm lg:col-span-2">
        <h3 className="flex items-center gap-1.5 font-semibold">
          <Globe size={16} /> Localization: {out.market}
        </h3>
        <p className="mt-1 text-xs text-slate-500">
          Transcreated copy on the same image and palette as the source variant. The DSP
          still holds the source-language creative; this is the brief for the local team.
        </p>
        {context && source && localized ? (
          <div className="mt-3 grid gap-4 md:grid-cols-2">
            <div>
              <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-slate-400">Source ({source.angle})</div>
              <AdCard variant={source} frame={context.creative.channel_context} brand={context.brand}
                imageSrc={context.imageSrc} imageError={context.imageError}
                palette={context.creative.palette ?? []} selected={false} />
            </div>
            <div>
              <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-indigo-500">Transcreated for {out.market}</div>
              <AdCard variant={localized} frame={context.creative.channel_context} brand={context.brand}
                imageSrc={context.imageSrc} imageError={context.imageError}
                palette={context.creative.palette ?? []} selected={false} />
            </div>
          </div>
        ) : (
          <div className="mt-2">
            <p className="font-medium">{out.headline}</p>
            <p className="text-sm text-slate-500">{out.tagline}</p>
          </div>
        )}
        {out.imagery_notes && (
          <div className="mt-3 rounded-lg bg-slate-50 px-3 py-2">
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">Imagery notes for the art director</div>
            <p className="text-xs text-slate-600">{out.imagery_notes}</p>
          </div>
        )}
        <Reasoning text={agent.reasoning} source={agent.source} reason={agent.fallback_reason} />
      </div>
    );
  }
  // Unknown agent: render its output fields generically.
  return (
    <div className="card-hover accent-violet rounded-xl bg-white p-4 shadow-sm">
      <h3 className="flex items-center gap-1.5 font-semibold"><Puzzle size={16} /> {title}</h3>
      <dl className="mt-2 space-y-1 text-sm">
        {Object.entries(out).filter(([k]) => k !== 'reasoning').map(([k, v]) => (
          <div key={k}>
            <dt className="text-xs font-semibold uppercase text-slate-400">{k.replace(/_/g, ' ')}</dt>
            <dd className="text-slate-700">{typeof v === 'string' ? v : JSON.stringify(v)}</dd>
          </div>
        ))}
      </dl>
      <Reasoning text={agent.reasoning} source={agent.source} reason={agent.fallback_reason} />
    </div>
  );
};

export default function Results({ run, runId }: { run: RunState; runId: string }) {
  const [tab, setTab] = useState('plan');
  // Local overrides for creative + image after a regen: we don't want to mutate
  // the parent RunState blob (that comes from polling), so we hold overlays here.
  const [creativeOverride, setCreativeOverride] = useState<AgentResult | null>(null);
  const [imageVersion, setImageVersion] = useState<number>(run.image_version ?? 0);
  // Start on the variant the backend activates by default (selected_variant, the
  // first angle) so the card that will reach the DSP is marked from the start.
  const defaultVariant = (run.result?.agents.creative?.output as CreativeOutput | undefined)?.selected_variant ?? 0;
  const [selectedVariant, setSelectedVariant] = useState<number>(defaultVariant);
  const [hasImage, setHasImage] = useState<boolean>(run.has_image);
  const [imageError, setImageError] = useState<string | undefined>(run.result?.image_error);
  // Regenerate in flight: drives the prompt / agent-thoughts loading states.
  const [regen, setRegen] = useState<{ busy: boolean; withImage: boolean }>({ busy: false, withImage: false });
  const [activationOverride, setActivationOverride] = useState<Activation | null>(null);
  const [updating, setUpdating] = useState(false);
  const [updateErr, setUpdateErr] = useState<string | null>(null);

  useEffect(() => {
    // If the parent run object changes (new run started), clear our overlays.
    setCreativeOverride(null);
    setImageVersion(run.image_version ?? 0);
    setSelectedVariant(defaultVariant);
    setHasImage(run.has_image);
    setImageError(run.result?.image_error);
    setRegen({ busy: false, withImage: false });
    setActivationOverride(null);
    setUpdateErr(null);
  }, [runId]);

  const r = run.result!;
  const { planner, media_buyer, analyst } = r.agents;
  const creative: AgentResult = creativeOverride ?? r.agents.creative;
  const creativeOut = creative.output as CreativeOutput;
  const extraNames = Object.keys(r.agents).filter((n) => !CORE.has(n));

  const tabs = [
    { key: 'plan', label: 'Plan', Icon: Wallet },
    { key: 'creative', label: 'Creative', Icon: Palette },
    { key: 'forecast', label: 'Forecast', Icon: TrendingUp },
    { key: 'launch', label: 'Activation', Icon: Rocket },
    ...(extraNames.length ? [{ key: 'extras', label: 'Extras', Icon: Puzzle }] : []),
  ];
  const active = tabs.some((t) => t.key === tab) ? tab : 'plan';

  // Assemble the image URL with cache-busting version. Falls back to null so
  // AdCard renders its "no image" placeholder for offline / errored runs.
  const imageSrc = hasImage ? `/api/run/${runId}/image?v=${imageVersion}` : null;

  const activation = activationOverride ?? r.activation;
  // The DSP creative is rebuilt when the run image is newer than the one it uses OR the
  // user picked a different variant: the copy is baked into the uploaded file, so a
  // new pick means a new creative even on the same picture.
  const isLiveDsp = activation?.mode === 'live' && !!activation?.ad_group_id;
  const dspImageVersion = activation?.image_version ?? -1;
  const pickedAngle = creativeOut.variants?.[selectedVariant]?.angle_id ?? `variant${selectedVariant + 1}`;
  const pickedLabel = creativeOut.variants?.[selectedVariant]?.angle ?? 'first';
  const variantChanged = !!activation?.creative_variant && activation.creative_variant !== pickedAngle;
  const imageChanged = imageVersion > dspImageVersion;
  const canUpdateDsp = isLiveDsp && hasImage && (imageChanged || variantChanged) && !regen.busy && !updating;
  const updateHint = !isLiveDsp
    ? 'Available when the run activated on a live DSP.'
    : regen.busy ? 'Waiting for the regenerated creative...'
    : !hasImage ? 'Regenerate the image first: the DSP creative needs one.'
    : imageChanged
      ? `The image changed since activation. Composes the ${pickedLabel} variant onto it and pushes it to ad group ${activation!.ad_group_id}.`
    : variantChanged
      ? `You picked the ${pickedLabel} variant; the DSP has ${activation!.creative_name || 'another variant'}. Pushes a new creative with this copy.`
      : 'The DSP creative already uses this image and variant.';
  // Cache-buster for the "as uploaded" preview: changes whenever a creative lands.
  const dspPreviewKey = `${activation?.creative_id ?? ''}-${activation?.image_version ?? -1}-${activation?.creative_variant ?? ''}`;
  const hasDspCreative = isLiveDsp && !!activation?.creative_id;

  const updateDsp = async () => {
    setUpdating(true);
    setUpdateErr(null);
    try {
      setActivationOverride(await api.updateActivation(runId, selectedVariant));
    } catch (e: any) {
      setUpdateErr(String(e?.message ?? e));
    } finally {
      setUpdating(false);
    }
  };

  // Agent thoughts come from the run's stage stream, which stops at the end of the
  // run. Overlay the regenerated Creative reasoning (and a "thinking" state while
  // the regen is in flight) so the panel tracks the Creative tab.
  const stages = run.stages.map((st) => {
    if (st.stage === 'activation') {
      if (updating) return { ...st, status: 'started' as const };
      return activationOverride?.reasoning ? { ...st, reasoning: activationOverride.reasoning } : st;
    }
    if (st.stage !== 'creative') return st;
    if (regen.busy) return { ...st, status: 'started' as const };
    if (!creativeOverride) return st;
    return { ...st, reasoning: creativeOverride.reasoning, source: creativeOverride.source,
             fallback_reason: creativeOverride.fallback_reason };
  });

  return (
    <div className="space-y-4">
      <div className="flex gap-1 rounded-xl bg-slate-100 p-1">
        {tabs.map(({ key, label, Icon }) => (
          <button key={key} onClick={() => setTab(key)}
            className={`flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium ${active === key ? 'bg-white shadow-sm' : 'text-slate-500'}`}>
            <Icon size={15} /> {label}
          </button>
        ))}
      </div>

      {active === 'plan' && (
        <PlanTab media_buyer={media_buyer} planner={planner} brief={r.brief} />
      )}

      {active === 'creative' && (
        <div className="space-y-4">
          <BrandDNA
            palette={creativeOut.palette ?? []}
            hardRules={creativeOut.hard_rules ?? []}
            style={creativeOut.style ?? '—'}
            tone={creativeOut.tone ?? '—'}
            topChannel={creativeOut.top_channel ?? 'Feed'}
            aspect={creativeOut.image_aspect ?? '1:1'}
          />

          {/* Variant carousel: three composite ad cards on device frames.
              Users click "Pick this variant" to select for activation. */}
          <div className="grid gap-4 md:grid-cols-3">
            {(creativeOut.variants ?? []).map((v, i) => (
              <AdCard
                key={v.angle_id}
                variant={v}
                frame={creativeOut.channel_context ?? 'feed'}
                brand={r.brief.brand_name}
                imageSrc={imageSrc}
                imageError={imageError}
                palette={creativeOut.palette ?? []}
                selected={selectedVariant === i}
                onPick={() => setSelectedVariant(i)}
              />
            ))}
            {/* Fallback for legacy runs without variants (shouldn't happen with new backend) */}
            {(!creativeOut.variants || creativeOut.variants.length === 0) && (
              <div className="col-span-3 rounded-xl bg-white p-4 text-sm text-slate-500 shadow-sm">
                <h2 className="text-xl font-bold">{creativeOut.headline}</h2>
                <p className="mb-3 text-slate-500">{creativeOut.tagline}</p>
                {Object.entries(creativeOut.channel_copy || {}).map(([ch, copy]) => (
                  <p key={ch} className="mb-2 text-sm">
                    <span className="font-semibold">{ch}</span>: {copy as string}
                  </p>
                ))}
              </div>
            )}
          </div>

          <RegenBar
            runId={runId}
            currentStyle={creativeOut.style ?? 'minimalist'}
            currentTone={creativeOut.tone ?? 'conversational'}
            selectedVariant={selectedVariant}
            selectedLabel={pickedLabel}
            onBusyChange={(busy, withImage) => setRegen({ busy, withImage })}
            onDone={(newCreative, ver, hasImg, imgErr) => {
              // Keep the user's variant pick: regenerating rewrites each angle in place.
              setCreativeOverride(newCreative);
              // Bump the image cache-buster so a regenerated image is fetched.
              if (hasImg) setImageVersion(ver);
              setHasImage(hasImg);
              setImageError(imgErr ?? undefined);
            }}
          />

          {/* Push a regenerated image to the live DSP ad group. Disabled until the
              run image is newer than the one the DSP creative was built from. */}
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-emerald-100 bg-emerald-50/50 p-3 shadow-sm">
            <button
              onClick={updateDsp}
              disabled={!canUpdateDsp}
              className="flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-1.5 text-sm font-semibold text-white shadow-sm disabled:cursor-not-allowed disabled:opacity-40"
            >
              {updating ? <Loader2 size={13} className="animate-spin" /> : <UploadCloud size={13} />}
              {updating ? 'updating DSP creative...' : 'Update DSP creative'}
            </button>
            <span className="text-xs text-slate-500">{updateHint}</span>
            {updateErr && <span className="w-full text-xs text-rose-600">error: {updateErr}</span>}
            {/* What the DSP actually received: the ad unit with the copy and brand badge
                baked in. This is the file a viewer sees in the DSP console. */}
            {hasDspCreative && (
              <div className="flex w-full flex-wrap items-start gap-3 border-t border-emerald-100 pt-3">
                <img
                  key={dspPreviewKey}
                  src={`/api/run/${runId}/dsp-image?k=${encodeURIComponent(dspPreviewKey)}`}
                  alt="DSP creative as uploaded"
                  className="max-h-48 rounded-md border border-slate-200 bg-white shadow-sm"
                />
                <div className="text-xs text-slate-600">
                  <div className="font-semibold text-slate-700">In the DSP now</div>
                  <div className="mt-0.5 break-all font-mono text-[11px]">{activation!.creative_name || activation!.creative_id}</div>
                  <div className="mt-1 text-slate-500">
                    Copy, call to action and brand badge are part of the uploaded file; the tag in the corner names the variant, image version and time.
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Image prompt of the picked variant (each variant carries its own; the picked
              one is what a regenerated image is rendered from). */}
          <details className="rounded-xl bg-white p-3 text-sm shadow-sm">
            <summary className="cursor-pointer text-xs font-semibold uppercase text-slate-500">
              image prompt ({pickedLabel} variant, grounded in the brand guidelines)
              {/* In the summary so it shows even while the panel is collapsed. */}
              {regen.busy && (
                <span className="ml-2 inline-flex items-center gap-1 font-medium normal-case text-indigo-600">
                  <Loader2 size={12} className="animate-spin" />
                  Creative agent is rewriting all three variants
                  {regen.withImage ? `, then rendering a new image from the ${pickedLabel} prompt...` : '...'}
                </span>
              )}
            </summary>
            <div className={`mt-2 rounded-lg bg-slate-900 p-3 font-mono text-xs text-slate-200 transition ${regen.busy ? 'opacity-40' : ''}`}>
              {creativeOut.variants?.[selectedVariant]?.image_prompt ?? creativeOut.image_prompt}
            </div>
            {(creativeOut.variants?.[selectedVariant]?.image_negative_prompt ?? creativeOut.image_negative_prompt) && (
              <div className="mt-1 text-[11px] text-slate-500">
                negative:{' '}
                <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono">
                  {creativeOut.variants?.[selectedVariant]?.image_negative_prompt ?? creativeOut.image_negative_prompt}
                </span>
              </div>
            )}
          </details>

          <details className="rounded-lg bg-white p-3 shadow-sm">
            <summary className="cursor-pointer text-xs font-semibold text-slate-500">
              <Brain size={13} className="mr-1 inline" /> Creative reasoning ({creative.source})
            </summary>
            <p className="mt-2 whitespace-pre-wrap text-sm text-slate-700">
              <TypeWriter text={creative.reasoning} />
            </p>
            {creative.source === 'fallback' && creative.fallback_reason && (
              <p className="mt-1 text-xs text-amber-700">why fallback: {creative.fallback_reason}</p>
            )}
          </details>
        </div>
      )}

      {active === 'extras' && (
        <div className="grid gap-4 lg:grid-cols-2">
          {extraNames.map((n) => (
            <ExtraAgentCard key={n} name={n} agent={r.agents[n]}
              // The ORIGINAL creative, not a regen override: the Localization agent ran
              // against the copy the pipeline produced, so that is the fair "before".
              context={{
                creative: r.agents.creative.output as CreativeOutput,
                brand: r.brief.brand_name,
                imageSrc,
                imageError,
              }} />
          ))}
        </div>
      )}

      {active === 'forecast' && <ForecastTab analyst={analyst} />}

      {active === 'launch' && !activation && (
        <div className="card-hover accent-amber rounded-xl bg-white p-4 shadow-sm">
          <h3 className="font-semibold">Not launched</h3>
          <p className="mt-2 text-sm text-slate-600">
            This run stopped after the agents: <span className="font-medium">Launch on the DSP</span> was
            off in the sidebar. Tick it and run again to watch the Activation agent create the campaign, ad group
            and creative (inactive, never served) through the DSP tools.
          </p>
        </div>
      )}

      {active === 'launch' && activation && (
        <div className={`card-hover rounded-xl bg-white p-4 shadow-sm ${activation.status.startsWith('CREATED') || activation.status === 'SIMULATED' ? 'accent-emerald' : 'accent-amber'}`}>
          <h3 className="font-semibold">
            Campaign <span className="font-mono">{activation.dsp_campaign_id}</span> is{' '}
            <span className={`rounded-full px-2 py-0.5 text-sm font-bold ${activation.status.startsWith('CREATED') || activation.status === 'SIMULATED' ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-700'}`}>
              {activation.status}
            </span>
          </h3>
          <div className="mt-3 space-y-1.5">
            {activation.steps.map((s: any, i: number) => (
              <div key={`${s.step}-${i}`} className="flex flex-wrap items-center gap-3 rounded-lg bg-slate-50 px-3 py-2 text-sm">
                <span className="font-mono text-xs text-slate-400">POST /{s.step}</span>
                <span className={`font-semibold ${s.status === 'OK' ? 'text-emerald-600' : 'text-amber-600'}`}>{s.status}</span>
                <span className="font-mono text-xs">{s.id}</span>
                {s.reason && <span className="w-full text-xs text-amber-700">{s.reason}</span>}
              </div>
            ))}
          </div>
          <p className="mt-3 text-xs text-slate-400">
            {activation.mode === 'live'
              ? activation.status === 'PARTIAL_NO_CREATIVE'
                ? 'The Activation agent created the campaign and ad group with the DSP tools (MCP via AgentCore Gateway; inactive, never served) and skipped the creative because there is no image yet. Regenerate the image on the Creative tab, then Update DSP creative.'
                : 'Created by the Activation agent through the DSP tools (MCP via AgentCore Gateway -> Lambda; inactive, never served). The agent never sees the DSP credentials: only the tools Lambda does.'
              : `${activation.steps.length} steps against the in-process DSP simulation: no DSP tools gateway is configured (or the engine runs offline).`}
          </p>
        </div>
      )}

      {/* Agent thoughts — persistent under every tab after the run finishes,
          but collapsed by default so it doesn't dominate the page. Click the
          header to reveal each agent's reasoning. */}
      <AgentThoughts stages={stages} defaultOpen={false} />
    </div>
  );
}
