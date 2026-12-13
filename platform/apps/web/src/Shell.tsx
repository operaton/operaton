// The signed-in client app (#27): one shell; the release from `GET /app/ui` decides the nav and
// pages, already filtered to this user's departments by the API.
import { ActionIcon, Alert, Anchor, Box, Button, Center, Group, Indicator, Loader, Menu, Popover, Stack, Switch, Text, Title } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BlocksApi, PageRenderer, defaultCasePage, tasksQuery } from "@zm/blocks";
import { AppFrame, ZmProvider } from "@zm/ui";
import { Bell, CalendarOff, CircleAlert, FilePen, Layers, ListTree, LogOut, UsersRound, Users } from "lucide-react";
import { lazy, Suspense, useEffect, useState, type ComponentType } from "react";
import { Link, Navigate, Route, Routes, useNavigate, useParams } from "react-router";
import { Team } from "./Team";

import { applyPreferences, savePreferences } from "./preferences";
import { api, askPreview, brandLook, currentUser, forget, loadUi, previewAsked, signOut, type AppUi, type Me, type Workspace } from "./session";

const PreviewBanner = lazy(() => import("./PreviewBanner"));

/** One of the client admin's pages: they share a chunk, loaded when one opens, since most people have none of them. */
function adminPage<P extends object>(pick: (pages: typeof import("./admin")) => ComponentType<P>): ComponentType<P> {
  const Page: ComponentType<P> = lazy(() => import("./admin").then((pages) => ({ default: pick(pages) })));
  return function AdminPage(props: P) {
    return (
      <Suspense fallback={<Loader aria-label="Loading the page" />}>
        <Page {...props} />
      </Suspense>
    );
  };
}
const Attention = adminPage((pages) => pages.Attention);
const Bulk = adminPage((pages) => pages.Bulk);
const ChangeRequests = adminPage((pages) => pages.ChangeRequests);
const Holidays = adminPage((pages) => pages.Holidays);
const Import = adminPage((pages) => pages.Import);
const Lists = adminPage((pages) => pages.Lists);
const People = adminPage((pages) => pages.People);

// the client admin's pages (S2-23, S2-24a), whatever the release holds
const ATTENTION = "admin/attention";
const PEOPLE = "admin/people";
const CHANGES = "admin/change-requests";
const LISTS = "admin/lists";
const HOLIDAYS = "admin/holidays";
const BULK = "admin/bulk";
const IMPORT = "admin/import";
// the lead's page (S3-34): level 2 and above anywhere
const TEAM = "team";
const TEAM_NAV = { key: TEAM, label: "Team", icon: UsersRound };
const ADMIN_NAV = [
  { key: ATTENTION, label: "Needs attention", icon: CircleAlert },
  { key: PEOPLE, label: "People", icon: Users },
  { key: LISTS, label: "Lists", icon: ListTree },
  { key: HOLIDAYS, label: "Holidays", icon: CalendarOff },
  { key: BULK, label: "Bulk actions", icon: Layers },
  { key: IMPORT, label: "Import", icon: ListTree },
  { key: CHANGES, label: "Change requests", icon: FilePen },
];

function NotFound() {
  return (
    <Stack align="flex-start" gap="xs">
      <Title order={1}>Page not found</Title>
      <Text c="dimmed">This page doesn't exist, or it isn't shared with your department.</Text>
      <Anchor component={Link} to="/app">
        Go to your home page
      </Anchor>
    </Stack>
  );
}

/** `/app` (the first nav item's page) and `/app/:page`. Case pages only open on a case. */
function PageRoute({ ui, pageKey }: { ui: AppUi; pageKey: string | undefined }) {
  const page = ui.pages.find((p) => p.key === pageKey && p.layout !== "case");
  return page ? <PageRenderer key={page.key} page={page} ui={ui} /> : <NotFound />;
}

/** `MX-{seq:4}` → /^MX-\d{4,}$/: the shell finds a case's flow from its code. */
function codePattern(pattern: string): RegExp {
  const parts = pattern.split(/\{seq:(\d)\}/);
  const source = parts.map((part, i) => (i % 2 ? `\\d{${part},}` : part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
  return new RegExp(`^${source.join("")}$`);
}

/** `/app/cases/:code`: the release's `case` page for the case's flow, or the built-in one. */
function CaseRoute({ ui }: { ui: AppUi }) {
  const { code = "" } = useParams();
  // ponytail: first flow whose pattern matches; read the flow from GET /app/cases/{code} (#91) if two flows share a pattern
  const flow = ui.flows.find((f) => codePattern(f.case_code).test(code));
  if (!flow) return <NotFound />;
  const page = ui.pages.find((p) => p.layout === "case" && p.flow === flow.key) ?? defaultCasePage(flow.key);
  return <PageRenderer key={code} page={page} ui={ui} />;
}

const BELL_POLL_MS = 60_000;

/** The bell (S3-33): the unread count, polled every minute; opened, the last 50 with a link each,
 * "Mark all read" and the switch for notification mail. Preview sessions have none. */
function NotificationsBell({ me }: { me: Me }) {
  const queries = useQueryClient();
  const [opened, setOpened] = useState(false);
  const count = useQuery({
    queryKey: ["notifications", "count"],
    queryFn: async () => (await api.GET("/app/notifications/count")).data?.unread ?? 0,
    refetchInterval: BELL_POLL_MS,
    retry: false,
  });
  const list = useQuery({
    queryKey: ["notifications", "list"],
    queryFn: async () => (await api.GET("/app/notifications")).data ?? [],
    enabled: opened,
  });
  const unread = count.data ?? 0;
  const refresh = () => queries.invalidateQueries({ queryKey: ["notifications"] });
  const markAllRead = async () => {
    await api.POST("/app/notifications/read", { body: { ids: null } });
    await refresh();
  };
  const emailOn = me.preferences.email_notifications !== "off";
  return (
    <Popover opened={opened} onChange={setOpened} position="bottom-end" width={360} shadow="md" withArrow>
      <Popover.Target>
        <ActionIcon
          variant="subtle"
          color="gray"
          size="lg"
          aria-label={unread > 0 ? `Notifications, ${unread} unread` : "Notifications"}
          onClick={() => setOpened((o) => !o)} // a controlled popover doesn't toggle itself
        >
          <Indicator label={unread > 99 ? "99+" : unread} disabled={unread === 0} size={16} offset={2}>
            <Bell size={18} strokeWidth={1.5} aria-hidden />
          </Indicator>
        </ActionIcon>
      </Popover.Target>
      <Popover.Dropdown>
        <Stack gap="xs">
          <Group justify="space-between">
            <Text fw={600}>Notifications</Text>
            <Button variant="subtle" size="compact-sm" disabled={unread === 0} onClick={() => void markAllRead()}>
              Mark all read
            </Button>
          </Group>
          {list.data?.length === 0 && <Text c="dimmed" size="sm">Nothing yet.</Text>}
          {list.data?.map((n) => (
            <Anchor
              key={n.id}
              component={Link}
              to={n.link}
              size="sm"
              fw={n.read ? 400 : 600}
              onClick={() => {
                setOpened(false);
                void api.POST("/app/notifications/read", { body: { ids: [n.id] } }).then(refresh);
              }}
            >
              {n.title}
            </Anchor>
          ))}
          <Switch
            label="Email me about these"
            checked={emailOn}
            onChange={(e) => {
              void api
                .PUT("/app/me/preferences", { body: { email_notifications: e.currentTarget.checked ? "on" : "off" } })
                .then(() => queries.invalidateQueries({ queryKey: ["me"] }));
            }}
          />
        </Stack>
      </Popover.Dropdown>
    </Popover>
  );
}

function Screen({ label }: { label: string }) {
  return (
    <Center mih="100vh">
      <Loader aria-label={label} />
    </Center>
  );
}

/** The client's square mark as the tab's icon (S3-39), while the shell is open. */
function useFavicon(href: string | null | undefined) {
  useEffect(() => {
    if (!href) return;
    const link = document.createElement("link");
    link.rel = "icon";
    link.href = href;
    document.head.append(link);
    return () => link.remove();
  }, [href]);
}

export function Shell({ workspace }: { workspace: Workspace | null }) {
  const navigate = useNavigate();
  const queries = useQueryClient();
  // the preview studio's look (S3-42): this preview's only, never saved
  const [previewLook, setPreviewLook] = useState(() => previewAsked().look);
  const me = useQuery({ queryKey: ["me"], queryFn: () => currentUser().then((user) => (user?.preview ? user : applyPreferences(user))) });
  const ui = useQuery({ queryKey: ["ui"], queryFn: loadUi, enabled: Boolean(me.data) });
  // the nav's count badges (#94); the same request as a `mine` task_inbox, so Home shares it
  const mine = useQuery({ ...tasksQuery(api, "mine"), enabled: Boolean(ui.data) });
  // the admin's count of stuck cases (#245), polled like the bell: nobody else hears of them
  const stuck = useQuery({
    queryKey: ["app", "admin", "attention"],
    queryFn: async () => {
      const { data } = await api.GET("/app/admin/attention");
      if (!data) throw new Error("attention");
      return data;
    },
    enabled: Boolean(me.data?.is_client_admin && !me.data.preview),
    refetchInterval: BELL_POLL_MS,
  });
  const path = useParams()["*"] ?? "";
  const section = path.split("/")[0] || undefined;
  const brand = brandLook(ui.data?.client.brand) ?? brandLook(workspace?.brand);
  useFavicon(brand?.markUrl);

  if (me.data === null) return <Navigate to="/" replace />;
  // a preview (#42) is nobody: it keeps no appearance of its own and saves none
  const userId = me.data?.preview ? undefined : me.data?.id;
  const look = ui.data?.client ?? workspace ?? undefined;
  let body;
  if (me.isError) {
    body = (
      <Center mih="100vh">
        <Stack align="center">
          <Text>Can't reach Z-Matrix right now.</Text>
          <Button onClick={() => void me.refetch()}>Retry</Button>
        </Stack>
      </Center>
    );
  } else if (!me.data || ui.isPending) {
    body = <Screen label="Loading your workspace" />;
  } else {
    const release = ui.data;
    const home = release?.nav[0]?.page;
    const admin = me.data.is_client_admin;
    const lead = !me.data.preview && me.data.memberships.some((m) => m.level >= 2);
    // a department page's badge: the user's open tasks whose stage is in that department
    const department = (flow: string, stage: string | null) =>
      release?.flows.find((f) => f.key === flow)?.stages.find((s) => s.key === stage)?.department;
    const open = (page: string) => {
      const dept = release?.pages.find((p) => p.key === page)?.department;
      return dept ? mine.data?.rows.filter((t) => department(t.flow, t.stage) === dept).length : undefined;
    };
    const nav = (release?.nav ?? []).map((n) => ({ key: n.page, label: n.label, badge: open(n.page) }));
    body = (
      <AppFrame
        clientName={release?.client.name ?? me.data.client.name}
        brand={brand ?? { seed: me.data.client.slug }}
        nav={[...nav, ...(lead ? [TEAM_NAV] : []), ...(admin ? ADMIN_NAV.map((n) => (n.key === ATTENTION ? { ...n, badge: stuck.data?.length } : n)) : [])]}
        activeKey={path === TEAM || ADMIN_NAV.some((n) => n.key === path) ? path : (section ?? home)}
        onNavigate={(key) => navigate(`/app/${key}`)}
        user={{ name: me.data.name, email: me.data.email }}
        notifications={me.data.preview ? undefined : <NotificationsBell me={me.data} />}
        userMenu={
          <Menu.Item
            leftSection={<LogOut size={14} strokeWidth={1.5} aria-hidden />}
            onClick={async () => {
              // a preview (#42) only forgets its token: signing out would revoke the refresh
              // cookie of whoever is signed in to the client app in this browser
              if (me.data?.preview) forget();
              else await signOut();
              queries.clear(); // the next person in this tab must not see this one's data
              navigate("/");
            }}
          >
            {me.data.preview ? "Exit preview" : "Sign out"}
          </Menu.Item>
        }
      >
        {me.data.preview_as && (
          // the page's own heading starts below the banner, not against it (design QA, S2-19)
          <Box mb="lg">
            <Suspense fallback={null}>
              <PreviewBanner
                studio={me.data.preview_as}
                clientName={me.data.client.name}
                look={previewLook}
                onLook={setPreviewLook}
                onAsk={(change) => {
                  askPreview(change);
                  void queries.resetQueries(); // every read again, as the new persona or release
                }}
              />
            </Suspense>
          </Box>
        )}
        {lead && path === TEAM ? (
          <BlocksApi value={api}>
            <Team />
          </BlocksApi>
        ) : admin && path === ATTENTION ? (
          <Attention />
        ) : admin && path === PEOPLE ? (
          <People selfId={me.data.id} />
        ) : admin && path === LISTS ? (
          <Lists />
        ) : admin && path === HOLIDAYS ? (
          <Holidays />
        ) : admin && path === BULK && release ? (
          <Bulk ui={release} />
        ) : admin && path === IMPORT ? (
          <Import ui={release ?? null} />
        ) : admin && path === CHANGES ? (
          <ChangeRequests />
        ) : ui.isError ? (
          <Alert color="red" title="Couldn't load this workspace.">
            <Button mt="sm" variant="default" onClick={() => void ui.refetch()}>
              Retry
            </Button>
          </Alert>
        ) : !release ? (
          <Text c="dimmed">Nothing has been published for this workspace yet.</Text>
        ) : (
          <BlocksApi value={api}>
            <Routes>
              <Route index element={<PageRoute ui={release} pageKey={home} />} />
              <Route path="cases/:code" element={<CaseRoute ui={release} />} />
              <Route path=":page" element={<PageRoute ui={release} pageKey={section} />} />
              <Route path="*" element={<NotFound />} />
            </Routes>
          </BlocksApi>
        )}
      </AppFrame>
    );
  }
  return (
    <ZmProvider
      client={look}
      look={me.data?.preview ? previewLook : undefined}
      userId={userId}
      onAppearanceChange={userId ? (change) => void savePreferences(userId, change) : undefined}
    >
      {body}
    </ZmProvider>
  );
}
