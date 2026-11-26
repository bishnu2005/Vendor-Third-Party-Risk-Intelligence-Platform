"use client";

import { type FormEvent, useState } from "react";
import { Button, ErrorBanner, Field, Input, Select } from "@/components/ui";
import type { ProfileValue, Vendor, VendorInput } from "@/lib/api";

type FieldType = "text" | "number" | "boolean";
interface ProfileRow {
  id: number;
  key: string;
  type: FieldType;
  value: string;
}

let rowSeq = 0;
const newRow = (key = "", type: FieldType = "text", value = ""): ProfileRow => ({ id: ++rowSeq, key, type, value });

function rowsFromProfile(profile: Record<string, ProfileValue>): ProfileRow[] {
  return Object.entries(profile).map(([k, v]) =>
    typeof v === "boolean" ? newRow(k, "boolean", String(v))
      : typeof v === "number" ? newRow(k, "number", String(v))
        : newRow(k, "text", v == null ? "" : String(v)));
}

function rowsToProfile(rows: ProfileRow[]): Record<string, ProfileValue> {
  const out: Record<string, ProfileValue> = {};
  for (const row of rows) {
    const key = row.key.trim();
    if (!key && !row.value.trim()) continue; // ignore fully blank rows
    if (!key) throw new Error("Every profile field needs a name.");
    if (key.startsWith("$") || key.includes(".")) throw new Error(`Field name "${key}" cannot start with $ or contain a dot.`);
    if (key in out) throw new Error(`Duplicate profile field "${key}".`);
    if (row.type === "number") {
      const n = Number(row.value);
      if (row.value.trim() === "" || !Number.isFinite(n)) throw new Error(`"${key}" must be a number.`);
      out[key] = n;
    } else if (row.type === "boolean") {
      out[key] = row.value === "true";
    } else {
      out[key] = row.value.trim();
    }
  }
  return out;
}

export default function VendorForm({ initial, submitLabel, onSubmit, onCancel }: {
  initial?: Vendor;
  submitLabel: string;
  onSubmit: (data: VendorInput) => Promise<void>;
  onCancel?: () => void;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [industry, setIndustry] = useState(initial?.industry ?? "");
  const [geography, setGeography] = useState(initial?.geography ?? "");
  const [rows, setRows] = useState<ProfileRow[]>(() =>
    initial && Object.keys(initial.profile_data).length ? rowsFromProfile(initial.profile_data) : [newRow()]);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const updateRow = (id: number, patch: Partial<ProfileRow>) =>
    setRows((rs) => rs.map((r) => (r.id === id ? { ...r, ...patch } : r)));

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    let profile_data: Record<string, ProfileValue>;
    try {
      profile_data = rowsToProfile(rows);
    } catch (err) {
      setError((err as Error).message);
      return;
    }
    setSaving(true);
    try {
      await onSubmit({ name: name.trim(), industry: industry.trim(), geography: geography.trim(), profile_data });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Vendor name">
          <Input required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} placeholder="Acme Logistics" />
        </Field>
        <Field label="Industry">
          <Input required maxLength={100} value={industry} onChange={(e) => setIndustry(e.target.value)} placeholder="Logistics" />
        </Field>
        <Field label="Geography">
          <Input required maxLength={100} value={geography} onChange={(e) => setGeography(e.target.value)} placeholder="EMEA" />
        </Field>
      </div>

      <div>
        <div className="mb-2 flex items-baseline justify-between">
          <p className="text-[13px] font-medium text-ink-2">Profile attributes</p>
          <p className="text-xs text-ink-3">Any vendor-specific fields, e.g. contract value, certifications.</p>
        </div>
        <div className="space-y-2">
          {rows.map((row) => (
            <div key={row.id} className="grid grid-cols-[1fr_auto] gap-2 sm:grid-cols-[1fr_8rem_1fr_auto]">
              <Input
                aria-label="Field name" maxLength={64} placeholder="Field name" value={row.key}
                onChange={(e) => updateRow(row.id, { key: e.target.value })}
              />
              <Select
                aria-label="Field type" value={row.type} className="order-last col-span-2 sm:order-none sm:col-span-1"
                onChange={(e) => {
                  const type = e.target.value as FieldType;
                  updateRow(row.id, { type, value: type === "boolean" ? "true" : "" });
                }}
              >
                <option value="text">Text</option>
                <option value="number">Number</option>
                <option value="boolean">Yes / No</option>
              </Select>
              {row.type === "boolean" ? (
                <Select aria-label="Field value" value={row.value} onChange={(e) => updateRow(row.id, { value: e.target.value })}>
                  <option value="true">Yes</option>
                  <option value="false">No</option>
                </Select>
              ) : (
                <Input
                  aria-label="Field value" maxLength={1000} placeholder="Value" value={row.value}
                  inputMode={row.type === "number" ? "decimal" : undefined}
                  onChange={(e) => updateRow(row.id, { value: e.target.value })}
                />
              )}
              <button
                type="button" aria-label="Remove field"
                className="rounded-full px-3 text-lg leading-none text-ink-3 hover:text-ink"
                onClick={() => setRows((rs) => (rs.length > 1 ? rs.filter((r) => r.id !== row.id) : [newRow()]))}
              >
                ×
              </button>
            </div>
          ))}
        </div>
        <Button type="button" variant="ghost" className="mt-2 px-0" disabled={rows.length >= 50}
          onClick={() => setRows((rs) => [...rs, newRow()])}>
          + Add field
        </Button>
      </div>

      {error && <ErrorBanner message={error} />}
      <div className="flex justify-end gap-2">
        {onCancel && <Button type="button" variant="secondary" onClick={onCancel}>Cancel</Button>}
        <Button type="submit" loading={saving}>{submitLabel}</Button>
      </div>
    </form>
  );
}
