// Connections (#245) on the client page: the endpoints the client's connector steps name, and where each sends. Only
// the owner sets a URL and its secret (the API keeps both sealed and never shows the secret again); the agent only
// names them.
import { Button, Group, Modal, PasswordInput, SegmentedControl, Stack, Text, TextInput, Title } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@zm/api-client";
import { DataTable, notifyError, notifyInfo } from "@zm/ui";
import { useState } from "react";
import { api, must } from "./session";

type Connection = components["schemas"]["ConnectionOut"];
type Kind = "hmac" | "bearer";

function SetUp({ clientId, connection }: { clientId: string; connection: Connection }) {
  const queries = useQueryClient();
  const [open, setOpen] = useState(false);
  const [url, setUrl] = useState("");
  const [kind, setKind] = useState<Kind>(connection.secret_kind ?? "hmac");
  const [secret, setSecret] = useState("");
  const [sending, setSending] = useState(false);
  const [refused, setRefused] = useState<string | undefined>();
  const close = () => {
    setOpen(false);
    setUrl("");
    setSecret("");
    setRefused(undefined);
  };
  const save = async () => {
    setSending(true);
    setRefused(undefined);
    try {
      const { error, response } = await api.PUT("/owner/clients/{client_id}/connections/{key}", {
        params: { path: { client_id: clientId, key: connection.key } },
        body: { url, kind, secret },
      });
      if (!response.ok) {
        const message = error?.detail ?? "Couldn't save the connection.";
        setRefused(message);
        notifyError(message);
        return;
      }
      notifyInfo("Connection saved", `${connection.key}: its steps use it from now on. Retry the ones that wait.`);
      close();
      await queries.invalidateQueries({ queryKey: ["connections", clientId] });
    } finally {
      setSending(false);
    }
  };
  return (
    <>
      <Button variant="default" size="compact-sm" onClick={() => setOpen(true)} aria-label={`${connection.host ? "Replace" : "Set up"} ${connection.key}`}>
        {connection.host ? "Replace" : "Set up"}
      </Button>
      <Modal opened={open} onClose={close} title={`Connection: ${connection.key}`}>
        <Stack gap="sm">
          <TextInput
            label="URL"
            type="url"
            description="Starts with https://. Each step posts its data here as JSON; redirects aren't followed."
            value={url}
            onChange={(e) => setUrl(e.currentTarget.value)}
            error={refused}
          />
          <SegmentedControl
            aria-label="How we prove it's us"
            value={kind}
            onChange={(v) => setKind(v as Kind)}
            data={[
              { value: "hmac", label: "Signature (HMAC)" },
              { value: "bearer", label: "Bearer token" },
            ]}
          />
          <Text size="sm" c="dimmed">
            {kind === "hmac"
              ? "We sign each request: X-Zm-Signature: sha256=<HMAC-SHA256 of \"<X-Zm-Timestamp>.<X-Zm-Delivery>.<body>\", hex>. X-Zm-Delivery stays the same when we try again, so the other side can ignore a repeat."
              : "We send Authorization: Bearer <secret>, and X-Zm-Delivery, which stays the same when we try again."}
          </Text>
          <PasswordInput label="Secret" description="At least 16 characters; not shown again" value={secret} onChange={(e) => setSecret(e.currentTarget.value)} />
          <Group justify="flex-end">
            <Button variant="default" onClick={close}>
              Cancel
            </Button>
            <Button disabled={!url || secret.length < 16} loading={sending} onClick={() => void save()}>
              Save connection
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}

export function Connections({ clientId }: { clientId: string }) {
  const found = useQuery({
    queryKey: ["connections", clientId],
    queryFn: () => must(api.GET("/owner/clients/{client_id}/connections", { params: { path: { client_id: clientId } } })),
  });
  if (found.data?.length === 0) return null; // no step of the draft or the live release names one
  return (
    <Stack gap="sm">
      <Title order={2} size="h3">
        Connections
      </Title>
      <DataTable
        caption="Connections"
        rows={found.data ?? []}
        rowKey={(c) => c.key}
        loading={found.isPending}
        error={found.isError ? "Couldn't load the connections." : null}
        onRetry={() => void found.refetch()}
        emptyText="No connections"
        columns={[
          { key: "key", header: "Connection", render: (c) => c.key },
          { key: "used_by", header: "Steps", render: (c) => c.used_by.join(", ") },
          { key: "host", header: "Sends to", render: (c) => c.host ?? "Not set up: its steps wait under Needs attention" },
          { key: "secret", header: "Secret", render: (c) => (c.secret_kind ? `${c.secret_kind === "hmac" ? "Signature" : "Bearer"}, set` : "") },
          { key: "set", header: "Action", render: (c) => <SetUp clientId={clientId} connection={c} /> },
        ]}
      />
    </Stack>
  );
}
