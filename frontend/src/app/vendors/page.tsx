"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import VendorForm from "@/components/VendorForm";
import { Button, Card, CardHeader, DemoBadge, EmptyState, ErrorBanner, Input, Loading, PageHeader, TierBadge } from "@/components/ui";
import { api, type Vendor, type VendorInput } from "@/lib/api";
import { formatDate, formatScore } from "@/lib/format";

export default function VendorsPage() {
  const router = useRouter();
  const [vendors, setVendors] = useState<Vendor[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [query, setQuery] = useState("");

  const load = useCallback(async () => {
    setError(null);
    try {
      setVendors(await api.listVendors());
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial data fetch from the API
    load();
  }, [load]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!vendors || !q) return vendors;
    return vendors.filter((v) => [v.name, v.industry, v.geography].some((s) => s.toLowerCase().includes(q)));
  }, [vendors, query]);

  async function handleCreate(data: VendorInput) {
    const vendor = await api.createVendor(data);
    router.push(`/vendors/${vendor.id}`);
  }

  return (
    <>
      <PageHeader
        title="Vendors"
        subtitle="Third parties in your portfolio and the result of their latest risk analysis."
        action={!creating && <Button onClick={() => setCreating(true)}>Add vendor</Button>}
      />

      {creating && (
        <Card className="mb-6">
          <CardHeader title="New vendor" subtitle="After saving, add risk records and run an analysis." />
          <VendorForm submitLabel="Create vendor" onSubmit={handleCreate} onCancel={() => setCreating(false)} />
        </Card>
      )}

      {error && <div className="mb-6"><ErrorBanner message={error} onRetry={load} /></div>}
      {!vendors && !error && <Loading />}

      {vendors && vendors.length === 0 && !creating && (
        <EmptyState title="No vendors yet">Add your first vendor to start ingesting risk records.</EmptyState>
      )}

      {vendors && vendors.length > 0 && (
        <Card className="p-0 sm:p-0">
          <div className="border-b border-line p-4">
            <Input
              type="search" placeholder="Search by name, industry or geography" value={query}
              onChange={(e) => setQuery(e.target.value)} aria-label="Search vendors" className="max-w-sm"
            />
          </div>
          <ul className="divide-y divide-[var(--border)]">
            {filtered?.map((v) => (
              <li key={v.id}>
                <Link href={`/vendors/${v.id}`}
                  className="flex flex-wrap items-center justify-between gap-3 px-4 py-4 transition hover:bg-surface-2 sm:px-6">
                  <div className="min-w-0">
                    <p className="flex items-center gap-2 font-medium">
                      <span className="truncate">{v.name}</span>
                      {v.is_demo && <DemoBadge />}
                    </p>
                    <p className="text-sm text-ink-2">{v.industry} · {v.geography}</p>
                  </div>
                  <div className="flex items-center gap-4 text-sm">
                    {v.latest_analysis ? (
                      <>
                        <span className="tabular text-ink-2">
                          Score <span className="font-medium text-ink">{formatScore(v.latest_analysis.score)}</span>
                        </span>
                        <TierBadge tier={v.latest_analysis.risk_tier} />
                      </>
                    ) : (
                      <span className="text-ink-3">Not analyzed</span>
                    )}
                    <span className="hidden text-xs text-ink-3 md:inline">Added {formatDate(v.created_at)}</span>
                    <span aria-hidden className="text-ink-3">›</span>
                  </div>
                </Link>
              </li>
            ))}
            {filtered?.length === 0 && <li className="px-6 py-8 text-center text-sm text-ink-2">No vendors match “{query}”.</li>}
          </ul>
        </Card>
      )}
    </>
  );
}
