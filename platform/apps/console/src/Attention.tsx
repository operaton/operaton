// Needs attention (#245, #261) on the client page: the client's cases a failed step holds up, with the engine's own
// message (a client admin doesn't see that one), and Retry once the cause is fixed. Nothing shows while nothing is stuck.
import { Button, Stack, Text, Title } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@zm/api-client";
import { DataTable, Notice, notifyError, notifyInfo } from "@zm/ui";
import { useState } from "react";
import { api, must } from "./session";

type Item = components["schemas"]["AttentionItem"];

/** A retry runs at once: one that fails again is back within this. */
const POLL_MS = 10_000;

function Retry({ clientId, item }: { clientId: string; item: Item }) {
  const queries = useQueryClient();
  const [busy, setBusy] = useState(false);
  const retry = async () => {
    setBusy(true);
    try {
      const { error, response } = await api.POST("/owner/clients/{client_id}/attention/{incident}/retry", {
        params: { path: { client_id: clientId, incident: item.id } },
      });
      if (response.ok) notifyInfo("Trying again", `${item.case_code} moves on if it works. If it fails again, it comes back to this list.`);
      else if (response.status !== 404) return notifyError(error?.detail ?? "Couldn't retry."); // 404: someone retried it already
      await queries.invalidateQueries({ queryKey: ["attention", clientId] });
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

export function Attention({ clientId }: { clientId: string }) {
  const found = useQuery({
    queryKey: ["attention", clientId],
    queryFn: () => must(api.GET("/owner/clients/{client_id}/attention", { params: { path: { client_id: clientId } } })),
    refetchInterval: POLL_MS,
  });
  if (found.isError) {
    return (
      <Notice tone="warning" title="Couldn't check for stuck cases.">
        <Button mt="sm" variant="default" onClick={() => void found.refetch()}>
          Retry
        </Button>
      </Notice>
    );
  }
  if (!found.data?.length) return null;
  return (
    <Stack gap="sm">
      <Title order={2} size="h3">
        Needs attention
      </Title>
      <DataTable
        caption="Stuck cases"
        rows={found.data}
        rowKey={(i) => i.id}
        emptyText="Nothing is stuck"
        columns={[
          { key: "case_code", header: "Case", render: (i) => i.case_code },
          { key: "stage", header: "Stage", render: (i) => i.stage ?? "" },
          {
            key: "step",
            header: "What happened",
            render: (i) => (
              <>
                {i.step ? `${i.step} didn't finish` : "Couldn't start"}
                <Text size="sm" c="dimmed">
                  {i.message ?? "No message from the engine"}
                </Text>
              </>
            ),
          },
          { key: "since", header: "Since", render: (i) => new Date(i.since).toLocaleString() },
          { key: "retry", header: "Action", render: (i) => <Retry clientId={clientId} item={i} /> },
        ]}
      />
    </Stack>
  );
}
