// S3-42: the preview studio's compare grid and "Use this look".
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ZmProvider } from "@zm/ui";
import { afterEach, expect, test, vi } from "vitest";
import { CompareGrid, cellUrl } from "./PreviewGrid";

const ID = "c0ffee00-0000-4000-8000-000000000001";
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const PERSONAS = [
  { value: "legal:1", label: "Legal L1" },
  { value: "management:2", label: "Management L2" },
];

afterEach(() => vi.unstubAllGlobals());

function stub() {
  const sent: { key: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (r: Request) => {
      const key = `${r.method} ${new URL(r.url).pathname}`;
      sent.push({ key, body: r.method === "GET" ? null : await r.json() });
      if (key.endsWith("/preview-token")) return json({ access_token: "p1", token_type: "bearer", expires_in: 900 });
      if (key.endsWith("/draft/theme")) return json({});
      return json({}, 404);
    }),
  );
  return sent;
}

test("a cell's URL carries its persona and look, and the token only in the fragment", () => {
  const url = new URL(cellUrl("p1", { as: "legal:1", theme: "espresso", accent: "blue", scheme: "dark", device: "phone", release: "live" }));
  expect(url.hash).toBe("#p1");
  expect(Object.fromEntries(url.searchParams)).toEqual({ as: "legal:1", theme: "espresso", accent: "blue", scheme: "dark", release: "live" });
  expect(new URL(cellUrl("p1", { as: "initiator", theme: "", accent: "", scheme: "auto", device: "desktop", release: "draft" })).search).toBe("?as=initiator");
});

test("Legal L1 on a phone and Management L2 on desktop render side by side; Use this look sets the draft's look", async () => {
  const sent = stub();
  const user = userEvent.setup();
  render(
    <ZmProvider env="test">
      <CompareGrid clientId={ID} personas={PERSONAS} opened onClose={() => {}} />
    </ZmProvider>,
  );
  await user.click(await screen.findByRole("button", { name: "Show previews" }));
  const phone = await screen.findByTitle("Legal L1, phone");
  const desktop = screen.getByTitle("Management L2, desktop");
  expect(phone.getAttribute("width")).toBe("390");
  expect(desktop.getAttribute("width")).toBe("1440");
  expect(phone.getAttribute("src")).toContain("as=legal%3A1");
  expect(sent.filter((s) => s.key.endsWith("/preview-token"))).toHaveLength(1); // one token for every cell

  const first = screen.getByRole("group", { name: "Preview 1" });
  const use = within(first).getByRole("button", { name: "Use this look" });
  expect((use as HTMLButtonElement).disabled).toBe(true); // nothing tried yet
  await user.selectOptions(within(first).getByLabelText("Look"), "espresso");
  expect(phone.getAttribute("src")).toContain("theme=espresso"); // the preview only
  expect(sent.some((s) => s.key.endsWith("/draft/theme"))).toBe(false);
  await user.click(use);
  expect(await screen.findByRole("status")).toBeDefined();
  expect(sent.find((s) => s.key.endsWith("/draft/theme"))?.body).toEqual({ theme: "espresso", accent: null });

  await user.click(screen.getByRole("button", { name: "Add a preview" }));
  await user.click(screen.getByRole("button", { name: "Add a preview" }));
  expect((screen.getByRole("button", { name: "Add a preview" }) as HTMLButtonElement).disabled).toBe(true); // 4 at most
  await user.click(screen.getByRole("button", { name: "Remove preview 4" }));
  expect(screen.queryByRole("group", { name: "Preview 4" })).toBeNull();
});
