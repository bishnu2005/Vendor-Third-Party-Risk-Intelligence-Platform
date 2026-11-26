"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { BarList, StackedBar } from "@/components/charts";
import { Card, CardHeader, EmptyState, ErrorBanner, Loading, PageHeader, Stat } from "@/components/ui";
import { api, type AnalyticsSummary, type ScoringConfig } from "@/lib/api";
import { CATEGORIES, CATEGORY_COLOR, CATEGORY_LABEL, TIER_COLOR, TIERS, formatScore } from "@/lib/format";

interface OverviewData {
  summary: AnalyticsSummary;
  config: ScoringConfig;
  vendorCount: number;
}

export default function OverviewPage() {
  const [data, setData] = useState<OverviewData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [summary, config, vendors] = await Promise.all([api.summary(), api.scoringConfig(), api.listVendors()]);
      setData({ summary, config, vendorCount: vendors.length });
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial data fetch from the API
    load();
  }, [load]);

  return (
    <>
      <PageHeader
        title="Portfolio overview"
        subtitle="Risk posture across your vendor portfolio."
      />
      {error && <div className="mb-6"><ErrorBanner message={error} onRetry={load} /></div>}
      {!data && !error && <Loading />}
      {data && <OverviewContent {...data} />}
    </>
  );
}

function OverviewContent({ summary, config, vendorCount }: OverviewData) {
  const keywords = Object.entries(summary.keyword_frequency);
  return (
    <div className="space-y-6">
      <Card>
        <div className="grid grid-cols-2 gap-6 lg:grid-cols-4">
          <Stat label="Vendors analyzed" value={summary.total_analyzed} detail={`of ${vendorCount} in portfolio`} />
          <Stat
            label="Average risk score"
            value={<>{formatScore(summary.average_score)}<span className="text-lg text-ink-3"> / {config.max_score}</span></>}
            detail="Latest analysis per vendor"
          />
          <Stat label="Analyses run" value={summary.total_analyses} detail="Including superseded runs" />
          <Stat
            label="High or Critical"
            value={(summary.tier_distribution.High ?? 0) + (summary.tier_distribution.Critical ?? 0)}
            detail="Vendors needing priority action"
          />
        </div>
      </Card>

      {summary.total_analyzed === 0 && (
        <EmptyState title="No vendors analyzed yet">
          Add a vendor and its risk records on the <Link href="/vendors" className="text-accent hover:underline">Vendors</Link>{" "}
          page, then run an analysis to populate these metrics.
        </EmptyState>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Risk tier distribution" subtitle="Vendors by tier of their latest analysis." />
          <StackedBar
            segments={TIERS.map((tier) => ({
              key: tier,
              label: tier,
              value: summary.tier_distribution[tier] ?? 0,
              color: TIER_COLOR[tier],
              tooltip: `${tier}: ${summary.tier_distribution[tier] ?? 0} vendor(s)`,
            }))}
          />
        </Card>

        <Card>
          <CardHeader title="Signal frequency" subtitle="Risk signals detected, by category." />
          <BarList
            items={CATEGORIES.map((c) => ({
              key: c,
              label: CATEGORY_LABEL[c],
              value: summary.signal_frequency[c] ?? 0,
              color: CATEGORY_COLOR[c],
              tooltip: `${CATEGORY_LABEL[c]}: ${summary.signal_frequency[c] ?? 0} signal(s)`,
            }))}
          />
          {keywords.length > 0 && (
            <div className="mt-6">
              <p className="mb-2 text-[13px] text-ink-2">Top risk indicators</p>
              <div className="flex flex-wrap gap-2">
                {keywords.map(([k, n]) => (
                  <span key={k} className="rounded-full bg-surface-2 px-2.5 py-1 text-xs">
                    {k} <span className="tabular text-ink-3">×{n}</span>
                  </span>
                ))}
              </div>
            </div>
          )}
        </Card>
      </div>

    </div>
  );
}
