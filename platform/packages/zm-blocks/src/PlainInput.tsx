import { Checkbox, Select, TextInput } from "@mantine/core";
import type { components } from "@zm/api-client";

type Field = components["schemas"]["ReceivableField"];
const NUMERIC = new Set(["number", "currency", "percent", "rating"]);

/** One input for a field of a plain type, outside a form: an event marked received by hand (issue 244), a connector's
 * step done by hand (issue 245). */
export function PlainInput({ f, value, set }: { f: Field; value: unknown; set: (v: unknown) => void }) {
  if (f.type === "yes_no") return <Checkbox label={f.label} checked={value === true} onChange={(e) => set(e.currentTarget.checked)} />;
  if (f.type === "select") return <Select label={f.label} data={f.options} value={(value as string) ?? null} onChange={(v) => set(v ?? undefined)} clearable />;
  if (NUMERIC.has(f.type))
    // a plain number input: Mantine's NumberInput would pull its chunk into the initial bundle
    return (
      <TextInput
        label={f.label}
        type="number"
        value={typeof value === "number" ? String(value) : ""}
        onChange={(e) => set(e.currentTarget.value === "" ? undefined : Number(e.currentTarget.value))}
      />
    );
  const type = f.type === "date" ? "date" : "text";
  return <TextInput label={f.label} type={type} value={(value as string) ?? ""} onChange={(e) => set(e.currentTarget.value || undefined)} />;
}
