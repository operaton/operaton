// `/app/admin/holidays` (S3-58): the client admin keeps the days nobody works, which working-day SLAs skip. Data, not
// config: a holiday added here counts at once, with no publish. A region column shows only for a client that set
// regions (issue 256); otherwise every holiday is company-wide.
import { Button, Group, Select, Stack, TextInput } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@zm/api-client";
import { DataTable, notifyError, PageHeader, type Column } from "@zm/ui";
import { Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { must, save, type Errors } from "./People";
import { api } from "./session";

type HolidayOut = components["schemas"]["HolidayOut"];

const COMPANY = "";

/** `2026-11-08` as `Sun, 8 Nov 2026`: a calendar day, so read in UTC, never shifted by the browser's zone. */
export function dayLabel(day: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

export function Holidays() {
  const queries = useQueryClient();
  const found = useQuery({ queryKey: ["admin", "holidays"], queryFn: () => must(api.GET("/app/admin/holidays")) });
  const [day, setDay] = useState("");
  const [name, setName] = useState("");
  const [region, setRegion] = useState(COMPANY);
  const [errors, setErrors] = useState<Errors>({});
  const [busy, setBusy] = useState(false);
  const regions = found.data?.regions ?? [];
  const regionName = (key: string | null) => (key === null ? "All" : (regions.find((r) => r.key === key)?.name ?? key));

  async function add(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    const failed = await save(api.POST("/app/admin/holidays", { body: { date: day, name, region: region === COMPANY ? null : region } }));
    setBusy(false);
    if (failed) return setErrors(failed);
    setErrors({});
    setName("");
    await queries.invalidateQueries({ queryKey: ["admin", "holidays"] });
  }

  async function remove(h: HolidayOut) {
    try {
      const { error } = await api.DELETE("/app/admin/holidays/{holiday_id}", { params: { path: { holiday_id: h.id } } });
      if (error) throw new Error(error.detail ?? "Couldn't remove the holiday.");
      await queries.invalidateQueries({ queryKey: ["admin", "holidays"] });
    } catch (err) {
      notifyError(err instanceof Error ? err.message : "Couldn't remove the holiday.");
    }
  }

  const columns: Column<HolidayOut>[] = [
    { key: "date", header: "Date", render: (h) => dayLabel(h.date), sortValue: (h) => h.date },
    { key: "name", header: "Holiday" },
    ...(regions.length ? [{ key: "region", header: "Region", render: (h: HolidayOut) => regionName(h.region) }] : []),
    {
      key: "remove",
      header: "Remove",
      align: "right",
      render: (h) => (
        <Button variant="subtle" size="xs" leftSection={<Trash2 size={14} aria-hidden />} onClick={() => void remove(h)} aria-label={`Remove ${h.name}`}>
          Remove
        </Button>
      ),
    },
  ];

  return (
    <Stack gap="md">
      <PageHeader
        title="Holidays"
        description={`Days nobody works. Deadlines counted in working days skip them and the weekly days off${found.data ? `, in ${found.data.timezone} time` : ""}. A deadline already set keeps its date.`}
      />
      <form onSubmit={(e) => void add(e)}>
        <Group gap="sm" align="flex-start">
          <TextInput type="date" label="Date" required value={day} error={errors["/date"]} onChange={(e) => setDay(e.currentTarget.value)} w={180} />
          <TextInput label="Name" required value={name} error={errors["/name"]} onChange={(e) => setName(e.currentTarget.value)} w={260} />
          {regions.length > 0 && (
            <Select
              label="Region"
              data={[{ value: COMPANY, label: "All regions" }, ...regions.map((r) => ({ value: r.key, label: r.name }))]}
              value={region}
              allowDeselect={false}
              error={errors["/region"]}
              onChange={(v) => setRegion(v ?? COMPANY)}
              w={200}
            />
          )}
          <Button type="submit" mt={25} loading={busy} leftSection={<Plus size={16} aria-hidden />}>
            Add holiday
          </Button>
        </Group>
      </form>
      <DataTable
        caption="Holidays"
        columns={columns}
        rows={found.data?.holidays ?? []}
        rowKey={(h) => String(h.id)}
        loading={found.isPending}
        error={found.isError ? "Couldn't load the holidays." : null}
        onRetry={() => void found.refetch()}
        emptyText="No holidays yet: only the weekly days off are skipped"
      />
    </Stack>
  );
}
