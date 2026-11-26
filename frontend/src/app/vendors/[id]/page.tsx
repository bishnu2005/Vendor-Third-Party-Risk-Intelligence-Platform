"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import AnalysisView from "@/components/AnalysisView";
import VendorForm from "@/components/VendorForm";
import {
  Button, Card, CardHeader, CategoryChip, DemoBadge, EmptyState, ErrorBanner, Field, Input, Loading, PageHeader, Select, Textarea,
  TierBadge,
} from "@/components/ui";
import { api, ApiError, type Analysis, type RiskCategory, type RiskEvent, type Vendor, type VendorInput } from "@/lib/api";
import { CATEGORIES, CATEGORY_LABEL, formatDate, formatProfileValue, formatScore, humanizeKey } from "@/lib/format";

const MAX_EVENT_TEXT = 5000;

export default function VendorDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();

  const [vendor, setVendor] = useState<Vendor | null>(null);
  const [events, setEvents] = useState<RiskEvent[]>([]);
  const [analyses, setAnalyses] = useState<Analysis[]>([]);
  const [maxScore, setMaxScore] = useState<number>(90);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<{ message: string; notFound: boolean } | null>(null);

  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoadError(null);
    try {
      const [v, ev, an, cfg] = await Promise.all([
        api.getVendor(id), api.listRiskEvents(id), api.listAnalyses(id), api.scoringConfig(),
      ]);
      setVendor(v);
      setEvents(ev);
      setAnalyses(an);
      setMaxScore(cfg.max_score);
      setSelectedId(an[0]?.id ?? null);
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      setLoadError({ message: (e as Error).message, notFound: status === 404 || status === 400 });
    }
  }, [id]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial data fetch from the API
    load();
  }, [load]);

  async function handleUpdate(data: VendorInput) {
    const updated = await api.updateVendor(id, data);
    setVendor(updated);
    setEditing(false);
  }

  async function handleDelete() {
    setDeleting(true);
    setActionError(null);
    try {
      await api.deleteVendor(id);
      router.push("/vendors");
    } catch (e) {
      setActionError((e as Error).message);
      setDeleting(false);
    }
  }

  async function handleAnalyze() {
    setAnalyzing(true);
    setActionError(null);
    try {
      const result = await api.analyze(id);
      setAnalyses((prev) => [result, ...prev]);
      setSelectedId(result.id);
      setVendor((v) => v && {
        ...v,
        latest_analysis: { id: result.id, score: result.score, risk_tier: result.risk_tier, analyzed_at: result.analyzed_at },
      });
    } catch (e) {
      setActionError((e as Error).message);
    } finally {
      setAnalyzing(false);
    }
  }

  if (loadError) {
    return loadError.notFound ? (
      <EmptyState title="Vendor not found">
        It may have been deleted. <Link href="/vendors" className="text-accent hover:underline">Back to vendors</Link>
      </EmptyState>
    ) : (
      <ErrorBanner message={loadError.message} onRetry={load} />
    );
  }
  if (!vendor) return <Loading />;

  const selected = analyses.find((a) => a.id === selectedId) ?? null;
  const latest = analyses[0];
  const stale = latest ? events.length !== latest.events_analyzed : events.length > 0;
  const profileEntries = Object.entries(vendor.profile_data);

  return (
    <>
      <Link href="/vendors" className="mb-4 inline-block text-sm text-accent hover:underline">‹ Vendors</Link>
      <PageHeader
        title={<span className="break-words">{vendor.name}</span>}
        subtitle={<>{vendor.is_demo && <><DemoBadge />{" "}</>}{vendor.industry} · {vendor.geography} · Added {formatDate(vendor.created_at)}</>}
        action={vendor.latest_analysis && <TierBadge tier={vendor.latest_analysis.risk_tier} size="lg" />}
      />

      {actionError && <div className="mb-6"><ErrorBanner message={actionError} /></div>}

      <div className="grid gap-6 lg:grid-cols-5">
        <div className="space-y-6 lg:col-span-2">
          <Card>
            <CardHeader
              title="Profile"
              action={!editing && (
                <div className="flex gap-2">
                  <Button variant="secondary" onClick={() => { setEditing(true); setConfirmDelete(false); }}>Edit</Button>
                  {confirmDelete ? (
                    <>
                      <Button variant="danger" loading={deleting} onClick={handleDelete}>Confirm delete</Button>
                      <Button variant="secondary" onClick={() => setConfirmDelete(false)}>Keep</Button>
                    </>
                  ) : (
                    <Button variant="secondary" className="text-danger" onClick={() => setConfirmDelete(true)}>Delete</Button>
                  )}
                </div>
              )}
            />
            {confirmDelete && (
              <p className="-mt-2 mb-4 text-xs text-ink-2">
                Deleting removes this vendor, its risk records and its analysis history. This cannot be undone.
              </p>
            )}
            {editing ? (
              <VendorForm initial={vendor} submitLabel="Save changes" onSubmit={handleUpdate} onCancel={() => setEditing(false)} />
            ) : profileEntries.length ? (
              <dl className="divide-y divide-[var(--border)] text-sm">
                {profileEntries.map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-4 py-2.5">
                    <dt className="text-ink-2">{humanizeKey(k)}</dt>
                    <dd className="break-words text-right font-medium">{formatProfileValue(v)}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="text-sm text-ink-2">No additional profile attributes.</p>
            )}
          </Card>

          <RiskEvidenceCard vendorId={id} events={events} onAdded={(e) => setEvents((prev) => [...prev, e])} />
        </div>

        <div className="space-y-6 lg:col-span-3">
          <Card>
            <CardHeader
              title="Risk analysis"
              subtitle="Risk score, supporting evidence and recommended actions."
              action={
                <Button onClick={handleAnalyze} loading={analyzing}>
                  {analyzing ? "Analyzing…" : latest ? "Re-run analysis" : "Run analysis"}
                </Button>
              }
            />
            {stale && !analyzing && (
              <p className="mb-5 rounded-xl bg-surface-2 px-4 py-2.5 text-sm text-ink-2">
                {latest
                  ? "Risk records have changed since the last analysis. Re-run to update the score."
                  : events.length
                    ? "Risk records are ready. Run an analysis to score this vendor."
                    : "Add risk records first, then run an analysis."}
              </p>
            )}
            {selected ? (
              <>
                {selected.id !== latest?.id && (
                  <p className="mb-4 text-xs text-ink-2">
                    Viewing a historical analysis.{" "}
                    <button className="text-accent hover:underline" onClick={() => setSelectedId(latest.id)}>View latest</button>
                  </p>
                )}
                <AnalysisView analysis={selected} maxScore={maxScore} />
              </>
            ) : (
              !stale && <p className="text-sm text-ink-2">No analyses yet.</p>
            )}
          </Card>

          {analyses.length > 1 && (
            <Card>
              <CardHeader title="Analysis history" subtitle="Every run is stored for audit." />
              <ul className="divide-y divide-[var(--border)]">
                {analyses.map((a) => (
                  <li key={a.id}>
                    <button
                      onClick={() => setSelectedId(a.id)}
                      aria-current={a.id === selectedId ? "true" : undefined}
                      className={`flex w-full items-center justify-between gap-3 rounded-lg px-2 py-2.5 text-left text-sm transition
                        hover:bg-surface-2 ${a.id === selectedId ? "bg-surface-2" : ""}`}
                    >
                      <span className="text-ink-2">{formatDate(a.analyzed_at)}</span>
                      <span className="flex items-center gap-3">
                        <span className="tabular font-medium">{formatScore(a.score)}</span>
                        <TierBadge tier={a.risk_tier} />
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      </div>
    </>
  );
}

function RiskEvidenceCard({ vendorId, events, onAdded }: {
  vendorId: string;
  events: RiskEvent[];
  onAdded: (event: RiskEvent) => void;
}) {
  const [source, setSource] = useState("");
  const [category, setCategory] = useState<RiskCategory | "">("");
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const created = await api.createRiskEvent(vendorId, {
        source: source.trim(),
        event_text: text.trim(),
        ...(category ? { category } : {}),
      });
      onAdded(created);
      setText("");
      setCategory("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  const ordered = [...events].reverse();
  return (
    <Card>
      <CardHeader title="Risk evidence" subtitle="Records from audits, news, filings or incident logs." />
      <form onSubmit={handleSubmit} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Source">
            <Input required maxLength={100} value={source} onChange={(e) => setSource(e.target.value)} placeholder="e.g. Audit report" />
          </Field>
          <Field label="Category label">
            <Select value={category} onChange={(e) => setCategory(e.target.value as RiskCategory | "")}>
              <option value="">Unlabeled</option>
              {CATEGORIES.map((c) => <option key={c} value={c}>{CATEGORY_LABEL[c]}</option>)}
            </Select>
          </Field>
        </div>
        <Field label="Record text" hint={`${text.length.toLocaleString()} / ${MAX_EVENT_TEXT.toLocaleString()} characters`}>
          <Textarea
            required maxLength={MAX_EVENT_TEXT} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="Paste the relevant text, e.g. “The regulator opened an investigation into the vendor’s data handling.”"
          />
        </Field>
        {error && <ErrorBanner message={error} />}
        <div className="flex justify-end">
          <Button type="submit" loading={saving}>Add record</Button>
        </div>
      </form>

      <div className="mt-6 border-t border-line pt-4">
        <p className="mb-3 text-[13px] font-medium text-ink-2">Stored records ({events.length})</p>
        {ordered.length ? (
          <ul className="space-y-3">
            {ordered.map((e) => (
              <li key={e.id} className="rounded-xl bg-surface-2 p-3">
                <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-xs text-ink-2">
                  <span className="font-medium text-ink">{e.source}</span>
                  <span className="flex items-center gap-2">
                    {e.category && <CategoryChip category={e.category} />}
                    {formatDate(e.date_reported)}
                  </span>
                </div>
                <p className="whitespace-pre-wrap break-words text-sm">{e.event_text}</p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-ink-2">No risk records yet.</p>
        )}
      </div>
    </Card>
  );
}
