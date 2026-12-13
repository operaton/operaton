import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithZm } from "@zm/ui/test";
import { afterEach, expect, test, vi } from "vitest";
import { Connections } from "./Connections";

const CLIENT = "0c9f7a52-3b1e-4c8d-9f6a-2e5b7d1c4a90";
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const BOOKS = { key: "books", used_by: ["Invoice"], host: "books.example.com", secret_kind: "bearer", set_at: "2026-12-09T10:00:00Z" };
const ERP = { key: "erp", used_by: ["Create vendor"], host: null, secret_kind: null, set_at: null };

afterEach(() => vi.unstubAllGlobals());

function draw(found: unknown[], put: () => Response = () => new Response(null, { status: 204 })) {
  const sent: { path: string; body: unknown }[] = [];
  const fetched = vi.fn(async (r: Request) => {
    if (r.method !== "PUT") return json(found);
    sent.push({ path: new URL(r.url).pathname, body: await r.clone().json() });
    return put();
  });
  vi.stubGlobal("fetch", fetched);
  renderWithZm(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Connections clientId={CLIENT} />
    </QueryClientProvider>,
  );
  return { sent, fetched };
}

test("#245: the owner sets a connection's URL and secret; a refusal stays in the dialog", async () => {
  let refuse = true;
  const { sent } = draw([BOOKS, ERP], () => (refuse ? json({ detail: "The URL must start with https://" }, 422) : new Response(null, { status: 204 })));
  const user = userEvent.setup();
  expect(await screen.findByText("books.example.com")).toBeDefined();
  expect(screen.getByText("Not set up: its steps wait under Needs attention")).toBeDefined();
  await user.click(screen.getByRole("button", { name: "Set up erp" }));
  const dialog = within(await screen.findByRole("dialog", { name: "Connection: erp" }));
  const save = dialog.getByRole("button", { name: "Save connection" });
  await user.type(dialog.getByRole("textbox", { name: "URL" }), "http://erp.example.com");
  expect((save as HTMLButtonElement).disabled).toBe(true); // no secret yet
  await user.type(dialog.getByLabelText(/Secret/), "a-long-shared-secret");
  await user.click(save);
  expect(await dialog.findByText("The URL must start with https://")).toBeDefined();
  refuse = false;
  await user.click(save);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(sent.at(-1)).toEqual({
    path: `/owner/clients/${CLIENT}/connections/erp`,
    body: { url: "http://erp.example.com", kind: "hmac", secret: "a-long-shared-secret" },
  });
});

test("no connector steps, no section", async () => {
  const { fetched } = draw([]);
  await waitFor(() => expect(fetched).toHaveBeenCalled());
  await waitFor(() => expect(screen.queryByText("Connections")).toBeNull());
});
