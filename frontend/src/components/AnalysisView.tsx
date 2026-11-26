import { Fragment } from "react";
import { StackedBar } from "@/components/charts";
import { CategoryChip, TierBadge } from "@/components/ui";
import type { Analysis, DetectedSignal } from "@/lib/api";
import { CATEGORIES, CATEGORY_COLOR, CATEGORY_LABEL, formatDate, formatScore } from "@/lib/format";

const escapeRegExp = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Highlights the risk term inside the evidence sentence. */
function Evidence({ text, keyword }: { text: string; keyword: string }) {
  if (!keyword) return <>{text}</>;
  const parts = text.split(new RegExp(`\\b(${escapeRegExp(keyword)}\\w*)`, "gi"));
  return (
    <>
      {parts.map((part, i) =>
        i % 2 === 1 ? (
          <mark key={i} className="rounded bg-[color-mix(in_srgb,var(--accent)_16%,transparent)] px-0.5 text-ink">{part}</mark>
        ) : (
          <Fragment key={i}>{part}</Fragment>
        ),
      )}
    </>
  );
}

function SignalItem({ signal }: { signal: DetectedSignal }) {
  return (
    <li className="rounded-xl bg-surface-2 p-4">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
        <CategoryChip category={signal.category} />
        {signal.source && <span className="text-ink-3">{signal.source}</span>}
      </div>
      <blockquote className="border-l-2 border-line pl-3 text-sm leading-relaxed">
        <Evidence text={signal.context} keyword={signal.keyword_matched} />
      </blockquote>
    </li>
  );
}

function Summary({ text }: { text: string | null }) {
  if (!text) return null;
  return (
    <div className="rounded-xl bg-surface-2 p-4">
      <p className="mb-1.5 text-[13px] font-semibold">Summary</p>
      <p className="text-sm leading-relaxed">{text}</p>
    </div>
  );
}

export default function AnalysisView({ analysis, maxScore }: { analysis: Analysis; maxScore: number }) {
  const breakdown = analysis.category_breakdown ?? {};
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[13px] text-ink-2">Risk score</p>
          <p className="tabular mt-1 text-5xl font-semibold tracking-tight">
            {formatScore(analysis.score)}
            <span className="text-2xl font-normal text-ink-3"> / {maxScore}</span>
          </p>
        </div>
        <div className="text-right">
          <TierBadge tier={analysis.risk_tier} size="lg" />
          <p className="mt-2 text-xs text-ink-3">
            {formatDate(analysis.analyzed_at)} · {analysis.events_analyzed} record(s) analyzed
          </p>
        </div>
      </div>

      <Summary text={analysis.llm_explanation} />

      <div>
        <p className="mb-2 text-[13px] font-medium text-ink-2">Score composition</p>
        <StackedBar
          total={maxScore}
          segments={CATEGORIES.map((c) => ({
            key: c,
            label: CATEGORY_LABEL[c],
            value: breakdown[c] ?? 0,
            color: CATEGORY_COLOR[c],
            tooltip: `${CATEGORY_LABEL[c]}: +${breakdown[c] ?? 0} points`,
          }))}
        />
      </div>

      <div>
        <p className="mb-2 text-[13px] font-medium text-ink-2">
          Risk signals <span className="text-ink-3">({analysis.detected_signals.length})</span>
        </p>
        {analysis.detected_signals.length ? (
          <ul className="space-y-2">
            {analysis.detected_signals.map((s, i) => <SignalItem key={`${s.event_id}-${s.category}-${i}`} signal={s} />)}
          </ul>
        ) : (
          <p className="text-sm text-ink-2">No compliance, financial or operational signals were found in the records.</p>
        )}
      </div>

      <div>
        <p className="mb-2 text-[13px] font-medium text-ink-2">Recommended actions</p>
        {analysis.mitigation_areas.length ? (
          <ol className="space-y-2">
            {analysis.mitigation_areas.map((m, i) => (
              <li key={m} className="flex gap-3 text-sm">
                <span className="tabular flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-surface-2 text-xs font-semibold">
                  {i + 1}
                </span>
                <span className="pt-0.5">{m}</span>
              </li>
            ))}
          </ol>
        ) : (
          <p className="text-sm text-ink-2">No action required.</p>
        )}
      </div>

    </div>
  );
}
