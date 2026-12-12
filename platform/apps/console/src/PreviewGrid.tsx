// The preview studio's compare grid (S3-42): up to 4 previews of the draft side by side, each with
// its own persona, look, device and release, at fixed device widths in a CSS grid (Polypane and
// Responsively behave so; nobody resizes a split). One 15-minute token serves every cell: the
// persona and look are parameters of the cell's URL. The client app only lets the console frame
// it (`frame-ancestors`, apps/web/vercel.json). "Use this look" sets the client's preset and
// accent in the draft: an owner action, as the agent can't.
import { Box, CloseButton, Button, Group, Modal, NativeSelect, SegmentedControl, SimpleGrid, Stack, Text } from "@mantine/core";
import { ACCENTS, PRESETS, accentLabel } from "@zm/ui";
import { useState } from "react";
import { onWeb } from "./Preview";
import { api, must } from "./session";

export const DEVICES = { desktop: 1440, tablet: 834, phone: 390 } as const;
export type Device = keyof typeof DEVICES;
export type Cell = { as: string; theme: string; accent: string; scheme: "auto" | "light" | "dark"; device: Device; release: "draft" | "live" };
export const MAX_CELLS = 4;
const HEIGHT = 900; // the framed page's height, before it is scaled down
const FIT = 420; // the width a cell's frame is scaled to, at most

/** The client app's `/preview` URL drawing one cell: the token in the fragment, which no server sees. */
export function cellUrl(token: string, cell: Cell): string {
  const q = new URLSearchParams({ as: cell.as });
  if (cell.theme) q.set("theme", cell.theme);
  if (cell.accent) q.set("accent", cell.accent);
  if (cell.scheme !== "auto") q.set("scheme", cell.scheme);
  if (cell.release === "live") q.set("release", "live");
  return onWeb(`/preview?${q.toString()}#${token}`);
}

type Persona = { value: string; label: string };

function CellControls({ cell, personas, onChange }: { cell: Cell; personas: Persona[]; onChange: (cell: Cell) => void }) {
  return (
    <Group gap="xs" align="flex-end" wrap="wrap">
      <NativeSelect size="xs" label="Persona" value={cell.as} data={personas} onChange={(e) => onChange({ ...cell, as: e.currentTarget.value })} />
      <NativeSelect
        size="xs"
        label="Look"
        value={cell.theme}
        data={[{ value: "", label: "The draft's" }, ...Object.values(PRESETS).map((p) => ({ value: p.key, label: p.label }))]}
        onChange={(e) => onChange({ ...cell, theme: e.currentTarget.value })}
      />
      <NativeSelect
        size="xs"
        label="Accent"
        value={cell.accent}
        data={[{ value: "", label: "The look's" }, ...ACCENTS.map((a) => ({ value: a, label: accentLabel(a) }))]}
        onChange={(e) => onChange({ ...cell, accent: e.currentTarget.value })}
      />
      <NativeSelect
        size="xs"
        label="Scheme"
        value={cell.scheme}
        data={["auto", "light", "dark"].map((s) => ({ value: s, label: accentLabel(s) }))}
        onChange={(e) => onChange({ ...cell, scheme: e.currentTarget.value as Cell["scheme"] })}
      />
      <SegmentedControl
        size="xs"
        aria-label="Device"
        value={cell.device}
        data={Object.keys(DEVICES).map((d) => ({ value: d, label: accentLabel(d) }))}
        onChange={(d) => onChange({ ...cell, device: d as Device })}
      />
      <SegmentedControl
        size="xs"
        aria-label="Release"
        value={cell.release}
        data={[
          { value: "draft", label: "Draft" },
          { value: "live", label: "Live" },
        ]}
        onChange={(r) => onChange({ ...cell, release: r === "live" ? "live" : "draft" })}
      />
    </Group>
  );
}

function Frame({ token, cell, label }: { token: string; cell: Cell; label: string }) {
  const width = DEVICES[cell.device];
  const scale = Math.min(1, FIT / width);
  return (
    <Box w={width * scale} h={HEIGHT * scale} style={{ overflow: "hidden" }}>
      <iframe
        title={label}
        src={cellUrl(token, cell)}
        width={width}
        height={HEIGHT}
        style={{ border: 0, transform: `scale(${scale})`, transformOrigin: "0 0" }}
      />
    </Box>
  );
}

export function CompareGrid({ clientId, personas, opened, onClose }: { clientId: string; personas: Persona[]; opened: boolean; onClose: () => void }) {
  const path = { params: { path: { client_id: clientId } } };
  const first = personas[0]?.value ?? "";
  const blank = (as: string, device: Device): Cell => ({ as, theme: "", accent: "", scheme: "auto", device, release: "draft" });
  const [cells, setCells] = useState<Cell[]>(() => [blank(first, "phone"), blank(personas[1]?.value ?? first, "desktop")]);
  const [token, setToken] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [applied, setApplied] = useState<string | null>(null);
  const labelOf = (as: string) => personas.find((p) => p.value === as)?.label ?? as;

  async function show() {
    setFailed(null);
    try {
      const [department = "", level] = first.split(":");
      const body = { as: { department, level: Number(level) } };
      const { access_token } = await must(api.POST("/owner/clients/{client_id}/preview-token", { ...path, body }));
      setToken(access_token);
    } catch (e) {
      setFailed(e instanceof Error && e.message !== "Request failed" ? e.message : "Couldn't open the preview.");
    }
  }

  async function applyLook(cell: Cell) {
    setFailed(null);
    try {
      const body = { theme: cell.theme || null, accent: cell.accent || null };
      await must(api.PATCH("/owner/clients/{client_id}/draft/theme", { ...path, body }));
      setApplied(`The draft now uses ${cell.theme || "its preset"} with ${cell.accent || "the preset's accent"}.`);
    } catch {
      setFailed("Couldn't set the look.");
    }
  }

  const set = (i: number) => (cell: Cell) => setCells((all) => all.map((c, j) => (j === i ? cell : c)));
  return (
    <Modal opened={opened} onClose={onClose} fullScreen title="Compare previews">
      <Stack gap="sm">
        <Group gap="xs">
          <Button size="xs" onClick={() => void show()} disabled={!first}>
            {token ? "Reload previews" : "Show previews"}
          </Button>
          <Button size="xs" variant="default" disabled={cells.length >= MAX_CELLS} onClick={() => setCells((all) => [...all, blank(first, "tablet")])}>
            Add a preview
          </Button>
          {failed && (
            <Text size="sm" role="alert">
              {failed}
            </Text>
          )}
          {applied && (
            <Text size="sm" role="status">
              {applied}
            </Text>
          )}
        </Group>
        <SimpleGrid cols={{ base: 1, md: Math.min(cells.length, 2), xl: cells.length }} spacing="md">
          {cells.map((cell, i) => (
            <Stack key={i} gap="xs" aria-label={`Preview ${i + 1}`} role="group">
              <Group justify="space-between" wrap="nowrap">
                <CellControls cell={cell} personas={personas} onChange={set(i)} />
                <CloseButton aria-label={`Remove preview ${i + 1}`} disabled={cells.length < 2} onClick={() => setCells((all) => all.filter((_, j) => j !== i))} />
              </Group>
              <Button size="xs" variant="light" disabled={!cell.theme && !cell.accent} onClick={() => void applyLook(cell)}>
                Use this look
              </Button>
              {token && <Frame token={token} cell={cell} label={`${labelOf(cell.as)}, ${cell.device}`} />}
            </Stack>
          ))}
        </SimpleGrid>
      </Stack>
    </Modal>
  );
}
