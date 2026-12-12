// The preview studio's banner (S3-42): what the preview shows, and switches for it, Storybook-
// toolbar style. The persona, seed and release go to the API as headers (no new link); the look
// applies to this preview only, until the owner presses "Use this look" in the console.
// Loaded lazily: only previews draw it.
import { Button, Group, NativeSelect, SegmentedControl, Stack, Text } from "@mantine/core";
import type { components } from "@zm/api-client";
import { ACCENTS, Notice, PRESETS, accentLabel, type ZmLookOverride } from "@zm/ui";
import type { PreviewAsk } from "./session";

type Studio = components["schemas"]["PreviewStudioOut"];

export default function PreviewBanner({
  studio,
  clientName,
  look,
  onLook,
  onAsk,
}: {
  studio: Studio;
  clientName: string;
  look: ZmLookOverride | undefined;
  onLook: (look: ZmLookOverride) => void;
  onAsk: (change: PreviewAsk) => void;
}) {
  const side = studio.release === "live" ? "live release" : "draft";
  return (
    <Notice tone="warning" title={`Preview — ${side} of ${clientName} as ${studio.role}`}>
      <Stack gap="xs">
        <Text size="sm">Sample sites and tasks. Nothing here is live, and nothing can be changed.</Text>
        <Group gap="xs" align="flex-end" wrap="wrap">
          <NativeSelect
            size="xs"
            label="Persona"
            value={studio.persona}
            data={studio.personas.map((p) => ({ value: p.key, label: p.label }))}
            onChange={(e) => onAsk({ as: e.currentTarget.value })}
          />
          <SegmentedControl
            size="xs"
            aria-label="Release"
            value={studio.release}
            data={[
              { value: "draft", label: "Draft" },
              { value: "live", label: "Live" },
            ]}
            onChange={(value) => onAsk({ release: value === "live" ? "live" : "draft" })}
          />
          <NativeSelect
            size="xs"
            label="Look"
            value={look?.theme ?? ""}
            data={[{ value: "", label: "The client's" }, ...Object.values(PRESETS).map((p) => ({ value: p.key, label: p.label }))]}
            onChange={(e) => onLook({ ...look, theme: e.currentTarget.value || null })}
          />
          <NativeSelect
            size="xs"
            label="Accent"
            value={look?.accent ?? ""}
            data={[{ value: "", label: "The look's" }, ...ACCENTS.map((a) => ({ value: a, label: accentLabel(a) }))]}
            onChange={(e) => onLook({ ...look, accent: e.currentTarget.value || null })}
          />
          <SegmentedControl
            size="xs"
            aria-label="Scheme"
            value={look?.scheme ?? "auto"}
            data={[
              { value: "auto", label: "Auto" },
              { value: "light", label: "Light" },
              { value: "dark", label: "Dark" },
            ]}
            onChange={(value) => onLook({ ...look, scheme: value === "light" || value === "dark" ? value : null })}
          />
          <Button size="xs" variant="default" onClick={() => onAsk({ seed: studio.seed + 1 })}>
            Other sample data
          </Button>
        </Group>
        {studio.placeholder_brand && (
          // not dimmed: on the notice's tint, the dimmed grey falls below 4.5:1
          <Text size="xs">
            Logo: placeholder. The client has no logo yet, so a generated mark stands in.
          </Text>
        )}
      </Stack>
    </Notice>
  );
}
