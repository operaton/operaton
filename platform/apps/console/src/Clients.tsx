// Clients, their provisioning, look, publishing and client admin (#29, #34, #169). Provisioning
// itself is the worker's (#24, #25): the API queues the steps, and the client page polls them every 5 s.
import { Button, Code, Group, Modal, NativeSelect, SegmentedControl, Stack, Tabs, Text, TextInput, Title } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@zm/api-client";
import {
  AccentSwatches,
  accentLabel,
  DataTable,
  InviteLink,
  isAccent,
  Notice,
  notifyError,
  PageHeader,
  PresetPicker,
  resolvePreset,
  StatusPill,
  type StatusTone,
} from "@zm/ui";
import { useId, useRef, useState, type FormEvent } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { Dock } from "./agent/Dock";
import { Brand } from "./Brand";
import { ClientCards } from "./ClientCards";
import { EngineHistory } from "./EngineHistory";
import { Attention } from "./Attention";
import { Broadcasts } from "./Broadcasts";
import { Connections } from "./Connections";
import { Events } from "./Events";
import { onWeb } from "./Preview";
import { PublishDialog, SaveAsTemplate } from "./Publish";
import { RunningSites } from "./RunningSites";
import { api, must } from "./session";

type ClientOut = components["schemas"]["ClientOut"];
type StepOut = components["schemas"]["StepOut"];
type ReleaseOut = components["schemas"]["ReleaseOut"];
type ThemeIn = components["schemas"]["ThemeIn"];
type KpiScope = NonNullable<components["schemas"]["KpiScopeIn"]["kpi_scope"]>;
type InviteOut = components["schemas"]["InviteOut"];

export const CLIENT_STATUS: Record<ClientOut["status"], [StatusTone, string]> = {
  new: ["queued", "New"],
  provisioning: ["open", "Provisioning"],
  ready: ["done", "Ready"],
  failed: ["closed", "Failed"],
  suspended: ["closed", "Suspended"],
};
const STEP_STATUS: Record<StepOut["status"], [StatusTone, string]> = {
  pending: ["queued", "Pending"],
  running: ["open", "Running"],
  done: ["done", "Done"],
  failed: ["closed", "Failed"],
  needs_human: ["warning", "Needs a person"],
};

export function Status<S extends string>({ of, status }: { of: Record<S, [StatusTone, string]>; status: S }) {
  const [tone, label] = of[status];
  return <StatusPill tone={tone}>{label}</StatusPill>;
}

// --- `/`: the clients ------------------------------------------------------------------------

export function ClientsList() {
  const navigate = useNavigate();
  const clients = useQuery({ queryKey: ["clients"], queryFn: () => must(api.GET("/owner/clients")) });
  return (
    <>
      <PageHeader title="Clients" actions={<Button onClick={() => navigate("/clients/new")}>New client</Button>} />
      {clients.data?.length ? <ClientCards clients={clients.data} /> : null}
      <DataTable
        caption="Clients"
        rows={clients.data ?? []}
        rowKey={(c) => c.id}
        onRowClick={(c) => navigate(`/clients/${c.id}`)}
        loading={clients.isPending}
        error={clients.isError ? "Couldn't load the clients." : null}
        onRetry={() => void clients.refetch()}
        emptyText="No clients yet"
        columns={[
          { key: "name", header: "Name", sortValue: (c) => c.name },
          { key: "workspace_code", header: "Workspace code", render: (c) => <Code>{c.workspace_code}</Code> },
          { key: "status", header: "Status", render: (c) => <Status of={CLIENT_STATUS} status={c.status} /> },
          { key: "last_release", header: "Last release", render: (c) => (c.last_release ? `v${c.last_release}` : "—") },
        ]}
      />
    </>
  );
}

// --- `/clients/new` ---------------------------------------------------------------------------

const SLUG = /^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$/;
const CODE = /^[A-Za-z0-9][A-Za-z0-9-]{2,63}$/;
const ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";

/** Same rule as the API's `slugify`: `Matrix Retail` → `matrix-retail`. */
const slugify = (name: string) =>
  name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40)
    .replace(/-+$/, "");

type Field = "name" | "slug" | "workspace_code" | "template_key";

export function NewClient() {
  const navigate = useNavigate();
  const queries = useQueryClient();
  const templates = useQuery({ queryKey: ["templates"], queryFn: () => must(api.GET("/owner/templates")) });
  const [suffix] = useState(() => Array.from(crypto.getRandomValues(new Uint8Array(4)), (b) => ALPHABET[b % 36]).join(""));
  const [name, setName] = useState("");
  const [slugTyped, setSlug] = useState<string | null>(null); // null: follows the name
  const [codeTyped, setCode] = useState<string | null>(null); // null: follows the slug
  const [template, setTemplate] = useState("");
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({});
  const [pending, setPending] = useState(false);
  const slug = slugTyped ?? slugify(name);
  const code = codeTyped ?? (slug ? `${slug.toUpperCase()}-${suffix}` : "");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const found: Partial<Record<Field, string>> = {};
    if (!name.trim()) found.name = "Enter the client's name";
    if (!SLUG.test(slug)) found.slug = "Use lowercase letters, digits and hyphens (1–40, not at the ends)";
    if (!CODE.test(code)) found.workspace_code = "Use 3–64 letters, digits and hyphens";
    if (!template) found.template_key = "Choose a template";
    setErrors(found);
    if (Object.keys(found).length > 0) return;

    setPending(true);
    try {
      const body = { name: name.trim(), slug, workspace_code: code, template_key: template };
      const { data, error } = await api.POST("/owner/clients", { body });
      if (data) {
        queries.setQueryData(["client", data.id], data);
        void queries.invalidateQueries({ queryKey: ["clients"] });
        return navigate(`/clients/${data.id}`);
      }
      if (error.errors?.length) {
        return setErrors(Object.fromEntries(error.errors.map((f) => [f.path.slice(1), f.message])));
      }
      notifyError(error.detail ?? "Couldn't create the client.");
    } catch {
      notifyError("Can't reach Z-Matrix right now. Check your connection and try again.");
    } finally {
      setPending(false);
    }
  }

  return (
    <>
      <PageHeader title="New client" onBack={() => navigate("/")} backLabel="Back to clients" />
      <form onSubmit={submit} noValidate>
        <Stack maw={480}>
          <TextInput label="Name" required value={name} onChange={(e) => setName(e.currentTarget.value)} error={errors.name} autoFocus />
          <TextInput
            label="Slug"
            description="Names the client's Supabase project and Operaton service."
            required
            value={slug}
            onChange={(e) => setSlug(e.currentTarget.value)}
            error={errors.slug}
          />
          <TextInput
            label="Workspace code"
            description="People enter it on the sign-in page. It can't be changed once the client exists."
            required
            value={code}
            onChange={(e) => setCode(e.currentTarget.value)}
            error={errors.workspace_code}
            styles={{ input: { fontFamily: "var(--mantine-font-family-monospace)" } }}
          />
          <NativeSelect
            label="Template"
            required
            value={template}
            onChange={(e) => setTemplate(e.currentTarget.value)}
            error={templates.isError ? "Couldn't load the templates. Reload the page to try again." : errors.template_key}
            data={[{ value: "", label: "Select a template…" }, ...(templates.data ?? []).map((t) => ({ value: t.key, label: t.name }))]}
          />
          <Group>
            <Button type="submit" loading={pending}>
              Create client
            </Button>
          </Group>
        </Stack>
      </form>
    </>
  );
}

// --- the client's look (#34): its draft's theme preset and default accent (D19) ------------------

/** Arrow keys pick each preset card they pass; a pick is saved once the picker rests this long. */
const SETTLE_MS = 500;

function Look({ clientId }: { clientId: string }) {
  const queries = useQueryClient();
  const path = { params: { path: { client_id: clientId } } };
  const draft = useQuery({ queryKey: ["draft", clientId], queryFn: () => must(api.GET("/owner/clients/{client_id}/draft", path)) });
  const [picked, setPicked] = useState<string | null>(null); // a preset not saved yet
  const settling = useRef<ReturnType<typeof setTimeout>>(undefined);
  // the preset of the last PATCH sent: while one is in flight the draft above still shows the old one
  const sending = useRef<string | null>(null);
  // saves go out one at a time, in order, so a slow earlier one can't land after a later one
  const queue = useRef<Promise<void>>(Promise.resolve());
  if (draft.isPending) return null;
  if (!draft.data) {
    return (
      <Notice tone="error" title="Couldn't load the client's look.">
        <Button mt="sm" variant="default" onClick={() => void draft.refetch()}>
          Retry
        </Button>
      </Notice>
    );
  }
  const apps = (draft.data.workflow.apps ?? {}) as ThemeIn;
  const preset = resolvePreset(apps.theme);
  const accent = isAccent(apps.accent) ? apps.accent : null;

  /** Saves `change` with the preset still settling, if any. A new preset drops an accent that was only
   * the old preset's default (e.g. the template's), so the new preset's own default shows. */
  async function save(change: ThemeIn, theme = picked) {
    clearTimeout(settling.current);
    const run = queue.current.then(async () => {
      const from = resolvePreset(sending.current ?? preset.key);
      const body = theme && theme !== from.key ? { theme, ...(accent === from.defaultAccent && { accent: null }), ...change } : change;
      // nothing to save when the keys come to rest on the saved preset
      if (Object.keys(body).length > 0) {
        if (body.theme) sending.current = body.theme;
        queries.setQueryData(["draft", clientId], await must(api.PATCH("/owner/clients/{client_id}/draft/theme", { ...path, body })));
      }
    });
    queue.current = run.catch(() => undefined);
    try {
      await run;
    } catch (e) {
      sending.current = null; // not saved: the draft's own preset is the one to compare with
      notifyError(e instanceof Error && e.message !== "Request failed" ? e.message : "Couldn't save the look.");
    } finally {
      setPicked((p) => (p === theme ? null : p));
    }
  }

  function pick(theme: string) {
    setPicked(theme);
    clearTimeout(settling.current);
    settling.current = setTimeout(() => void save({}, theme), SETTLE_MS);
  }

  return (
    <Stack gap="sm">
      <Title order={2} size="h3">
        Look
      </Title>
      <Text size="sm">
        Saved to the draft. The sign-in page and every screen change once you publish; people can still pick their own accent.
      </Text>
      <PresetPicker label="Theme preset" value={picked ?? preset.key} onChange={pick} accent={accent} />
      <Text size="sm" fw={500}>
        Default accent
      </Text>
      <Group gap="md">
        <AccentSwatches value={accent ?? preset.defaultAccent} onChange={(choice) => void save({ accent: choice })} />
        {accent ? (
          <Button variant="subtle" size="compact-sm" onClick={() => void save({ accent: null })}>
            Use the preset's default
          </Button>
        ) : (
          <Text size="sm">{accentLabel(preset.defaultAccent)}, the preset's default</Text>
        )}
      </Group>
    </Stack>
  );
}

// --- whose cases the client's KPIs count (S3-41): its draft's `kpi_scope` --------------------------

const KPI_SCOPES: { value: KpiScope; label: string }[] = [
  { value: "viewer", label: "Each person's own" },
  { value: "client", label: "Every case" },
  { value: "switchable", label: "Switchable" },
];

function KpiScopes({ clientId }: { clientId: string }) {
  const queries = useQueryClient();
  const path = { params: { path: { client_id: clientId } } };
  const draft = useQuery({ queryKey: ["draft", clientId], queryFn: () => must(api.GET("/owner/clients/{client_id}/draft", path)) });
  const [saving, setSaving] = useState(false);
  if (!draft.data) return null; // the Look panel above says when the draft didn't load
  const value = ((draft.data.workflow as { kpi_scope?: KpiScope }).kpi_scope ?? "viewer") as KpiScope;

  async function save(kpi_scope: KpiScope) {
    setSaving(true);
    try {
      queries.setQueryData(["draft", clientId], await must(api.PATCH("/owner/clients/{client_id}/draft/kpi-scope", { ...path, body: { kpi_scope } })));
    } catch (e) {
      notifyError(e instanceof Error && e.message !== "Request failed" ? e.message : "Couldn't save the KPI scope.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Stack gap="sm">
      <Title order={2} size="h3">
        KPIs
      </Title>
      <Text size="sm">
        Whose cases the figures count: each person's own (as their case list), every case, or switchable, where each person picks Mine,
        Department or All. Saved to the draft; people see it after the next publish.
      </Text>
      <SegmentedControl aria-label="KPI scope" w="fit-content" disabled={saving} value={value} onChange={(v) => void save(v as KpiScope)} data={KPI_SCOPES} />
    </Stack>
  );
}

// --- the client admin (#169): invited here, with a one-time link to hand over -------------------

const EMAIL = /^[^@\s]+@[^@\s]+$/; // the API's rule

function InviteAdminForm({ clientId, onDone }: { clientId: string; onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [errors, setErrors] = useState<Partial<Record<"email" | "name", string>>>({});
  const [pending, setPending] = useState(false);
  const [sent, setSent] = useState<InviteOut | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const found: Partial<Record<"email" | "name", string>> = {};
    if (!EMAIL.test(email.trim())) found.email = "Enter an email address";
    if (!name.trim()) found.name = "Enter their name";
    setErrors(found);
    if (Object.keys(found).length > 0) return;

    setPending(true);
    try {
      const body = { email: email.trim(), name: name.trim() };
      const { data, error } = await api.POST("/owner/clients/{client_id}/client-admin", { params: { path: { client_id: clientId } }, body });
      if (data) return setSent(data);
      if (error.errors?.length) {
        return setErrors(Object.fromEntries(error.errors.map((f) => [f.path.slice(1), f.message])));
      }
      notifyError(error.detail ?? "Couldn't invite the client admin.");
    } catch {
      notifyError("Can't reach Z-Matrix right now. Check your connection and try again.");
    } finally {
      setPending(false);
    }
  }

  if (sent) {
    return (
      <Stack>
        <InviteLink url={onWeb(sent.invite_path)} expiresAt={sent.invite_expires_at} />
        <Group justify="flex-end">
          <Button onClick={onDone}>Done</Button>
        </Group>
      </Stack>
    );
  }
  return (
    <form onSubmit={submit} noValidate>
      <Stack>
        <TextInput label="Email" type="email" required autoFocus value={email} onChange={(e) => setEmail(e.currentTarget.value)} error={errors.email} />
        <TextInput label="Name" required value={name} onChange={(e) => setName(e.currentTarget.value)} error={errors.name} />
        <Group justify="flex-end">
          <Button type="submit" loading={pending}>
            Send invite
          </Button>
        </Group>
      </Stack>
    </form>
  );
}

function ClientAdmin({ clientId }: { clientId: string }) {
  const [inviting, setInviting] = useState(false);
  return (
    <Stack gap="sm">
      <Group justify="space-between">
        <Title order={2} size="h3">
          Client admin
        </Title>
        <Button variant="default" onClick={() => setInviting(true)}>
          Invite client admin
        </Button>
      </Group>
      <Text size="sm">The person who manages the client's people. Inviting someone again replaces their earlier link.</Text>
      <Modal opened={inviting} onClose={() => setInviting(false)} title="Invite client admin">
        <InviteAdminForm clientId={clientId} onDone={() => setInviting(false)} />
      </Modal>
    </Stack>
  );
}

// --- `/clients/:id` ---------------------------------------------------------------------------

export function ClientPage() {
  const { id = "" } = useParams();
  // Apply with agent (#46): /clients/<id>?apply=<change request id> opens the dock for it
  const applying = useSearchParams()[0].get("apply");
  const navigate = useNavigate();
  const queries = useQueryClient();
  const client = useQuery({
    queryKey: ["client", id],
    queryFn: () => must(api.GET("/owner/clients/{client_id}", { params: { path: { client_id: id } } })),
    refetchInterval: (q) => (q.state.data?.status === "ready" ? false : 5000), // publish refetches it
  });
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  // the dock's turn: each edit commits as it is made, so a publish meanwhile would take a half-done draft.
  // ponytail: this page's own turn only; one in another tab, or another owner's, can still be published
  // mid-way. A client-wide lock that turns share and publish takes would close that.
  const [turning, setTurning] = useState(false);
  const waiting = useId();

  if (client.isPending) return null;
  if (!client.data) {
    return (
      <Notice tone="error" title="Couldn't load this client.">
        <Button mt="sm" variant="default" onClick={() => void client.refetch()}>
          Retry
        </Button>
      </Notice>
    );
  }
  const c = client.data;
  const next = (c.releases[0]?.version ?? 0) + 1;
  const stuck = c.steps.filter((s) => s.status === "failed" || s.status === "needs_human");

  async function run(call: () => Promise<unknown>, failure: string) {
    setBusy(true);
    try {
      await call();
      await queries.invalidateQueries({ queryKey: ["client", id] });
    } catch (e) {
      notifyError(e instanceof Error && e.message !== "Request failed" ? e.message : failure);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Stack gap="xl">
      <PageHeader
        title={c.name}
        description={
          <>
            <Code>{c.workspace_code}</Code> · {c.slug} · template {c.template_key}
          </>
        }
        actions={<Status of={CLIENT_STATUS} status={c.status} />}
        onBack={() => navigate("/")}
        backLabel="Back to clients"
      />
      {client.isError && (
        <Notice tone="error" title="Couldn't refresh this client">
          <Text size="sm">Last updated {new Date(client.dataUpdatedAt).toLocaleTimeString()}.</Text>
        </Notice>
      )}

      <Tabs defaultValue={applying ? "configure" : "overview"}>
        <Tabs.List>
          <Tabs.Tab value="overview">Overview</Tabs.Tab>
          <Tabs.Tab value="configure" disabled={c.status !== "ready"}>
            Configure
          </Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="overview" pt="lg">
          <Stack gap="xl">
            <Stack gap="sm">
              <Group justify="space-between">
                <Title order={2} size="h3">
                  Provisioning
                </Title>
                {stuck.length > 0 && (
                  <Button
                    variant="default"
                    loading={busy}
                    onClick={() =>
                      run(() => must(api.POST("/owner/clients/{client_id}/provisioning/retry", { params: { path: { client_id: id } } })), "Couldn't retry.")
                    }
                  >
                    Retry failed step
                  </Button>
                )}
              </Group>
              {stuck
                .filter((s) => s.status === "needs_human")
                .map((s) => (
                  <Notice key={s.step} tone="warning" title={`${s.step} needs a person`}>
                    <Text size="sm">{s.last_error}</Text>
                    <Text size="sm" c="dimmed">
                      Then click Retry failed step.
                    </Text>
                  </Notice>
                ))}
              <DataTable
                caption="Provisioning"
                rows={c.steps}
                rowKey={(s) => s.step}
                emptyText="No steps queued"
                columns={[
                  { key: "seq", header: "#", align: "right" },
                  { key: "step", header: "Step", render: (s) => <Code>{s.step}</Code> },
                  { key: "status", header: "Status", render: (s) => <Status of={STEP_STATUS} status={s.status} /> },
                  { key: "attempts", header: "Attempts", align: "right" },
                  { key: "last_error", header: "Details", render: (s) => s.last_error ?? "" },
                ]}
              />
            </Stack>

            {c.status === "ready" && c.releases.length > 0 && <Attention clientId={id} />}

            {c.status === "ready" && <EngineHistory clientName={c.name} reading={c.engine_history} />}

            {c.status === "ready" && <Look clientId={id} />}

            {c.status === "ready" && <Brand clientId={id} clientName={c.name} slug={c.slug} />}

            {c.status === "ready" && <KpiScopes clientId={id} />}

            {c.status === "ready" && (
              <Stack gap="sm">
                <Group justify="space-between">
                  <Title order={2} size="h3">
                    Releases
                  </Title>
                  <Button disabled={turning} aria-describedby={turning ? waiting : undefined} onClick={() => setConfirming(true)}>
                    Publish draft as v{next}
                  </Button>
                </Group>
                {turning && (
                  <Text id={waiting} size="sm">
                    The agent is changing the draft in Configure. Publish once its turn ends.
                  </Text>
                )}
                <DataTable<ReleaseOut>
                  caption="Releases"
                  rows={c.releases}
                  rowKey={(r) => String(r.version)}
                  emptyText="Nothing published yet"
                  columns={[
                    { key: "version", header: "Version", render: (r) => `v${r.version}` },
                    { key: "published_at", header: "Published", render: (r) => new Date(r.published_at).toLocaleString() },
                    { key: "deployment_id", header: "Deployment", render: (r) => <Code>{r.deployment_id}</Code> },
                    { key: "template", header: "Template", render: (r) => <SaveAsTemplate clientId={id} version={r.version} /> },
                  ]}
                />
              </Stack>
            )}

            {/* an older release can have running sites to move (#66) */}
            {c.status === "ready" && c.releases.length > 1 && <RunningSites clientId={id} />}

            {/* webhooks of the live release's events (issue 244): the owner sets their secrets */}
            {c.status === "ready" && c.releases.length > 0 && <Events clientId={id} />}

            {/* the endpoints the connector steps name (#245); a draft's too, so they're set up before Publish */}
            {c.status === "ready" && <Connections clientId={id} />}

            {/* broadcast steps of the live release (issue 248): sent to many running cases */}
            {c.status === "ready" && c.releases.length > 0 && <Broadcasts clientId={id} />}

            {c.status === "ready" && <ClientAdmin clientId={id} />}
          </Stack>
        </Tabs.Panel>
        {/* the agent dock (#41); kept mounted, so a conversation survives a look at the overview */}
        <Tabs.Panel value="configure" pt="lg">
          {c.status === "ready" && <Dock clientId={id} clientName={c.name} next={next} applying={applying} onTurn={setTurning} />}
        </Tabs.Panel>
      </Tabs>

      <PublishDialog clientId={id} clientName={c.name} next={next} opened={confirming} onClose={() => setConfirming(false)} />
    </Stack>
  );
}
