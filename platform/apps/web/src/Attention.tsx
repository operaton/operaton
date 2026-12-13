// `/app/admin/attention` (#245, #261): the cases a failed step holds up, for the client admin, with Retry. The nav badge
// (Shell.tsx) counts them. A fixed route of the shell, loaded only when opened.
import { Anchor, Button, Stack, Text } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@zm/api-client";
import { DataTable, notifyError, notifyInfo, PageHeader } from "@zm/ui";
import { useState } from "react";
import { Link } from "react-router";
import { must } from "./People";
import { api } from "./session";

type Item = components["schemas"]["AttentionItem"];

const KEY = ["app", "admin", "attention"];
/** A retry runs at once: one that fails again is back within this. */
const POLL_MS = 10_000;

const what = (i: Item) => (i.step ? `${i.step} didn't finish` : "Couldn't start");

function Retry({ item }: { item: Item }) {
  const queries = useQueryClient();
  const [busy, setBusy] = useState(false);
  const retry = async () => {
    setBusy(true);
    try {
      const { error, response } = await api.POST("/app/admin/attention/{incident}/retry", { params: { path: { incident: item.id } } });
      if (response.ok) notifyInfo("Trying again", `${item.case_code} moves on if it works. If it fails again, it comes back to this list.`);
      else if (response.status !== 404) return notifyError(error?.detail ?? "Couldn't retry."); // 404: someone retried it already
      await queries.invalidateQueries({ queryKey: KEY });
    } catch {
      notifyError("Couldn't retry."); // the network
    } finally {
      setBusy(false);
    }
  };
  return (
    <Button variant="default" size="compact-sm" loading={busy} onClick={() => void retry()} aria-label={`Retry ${item.case_code}`}>
      Retry
    </Button>
  );
}

export function Attention() {
  const found = useQuery({
    queryKey: KEY,
    queryFn: () => must(api.GET("/app/admin/attention")),
    refetchInterval: POLL_MS,
  });
  return (
    <Stack gap="lg">
      <PageHeader title="Needs attention" description="Cases that can't move because an automatic step failed, the longest wait first." />
      <DataTable
        caption="Stuck cases"
        rows={found.data ?? []}
        rowKey={(i) => i.id}
        loading={found.isPending}
        error={found.isError ? "Couldn't load the stuck cases." : null}
        onRetry={() => void found.refetch()}
        emptyText="Nothing is stuck"
        columns={[
          {
            key: "case_code",
            header: "Case",
            render: (i) => (
              <Anchor component={Link} to={`/app/cases/${i.case_code}`}>
                {i.case_code}
              </Anchor>
            ),
          },
          { key: "stage", header: "Stage", render: (i) => i.stage ?? "" },
          {
            key: "step",
            header: "What happened",
            render: (i) => (
              <>
                {what(i)}
                <Text size="sm" c="dimmed">
                  {i.message ?? "If a retry doesn't help, the platform team can see why."}
                </Text>
              </>
            ),
          },
          { key: "since", header: "Since", render: (i) => new Date(i.since).toLocaleString() },
          { key: "retry", header: "", render: (i) => <Retry item={i} /> },
        ]}
      />
    </Stack>
  );
}
