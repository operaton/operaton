import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithZm } from "@zm/ui/test";
import { afterEach, expect, test, vi } from "vitest";
import { Attention } from "./Attention";

const CLIENT = "0c9f7a52-3b1e-4c8d-9f6a-2e5b7d1c4a90";
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const STUCK = { id: "i1", case_code: "MX-0007", flow: "store_launch", stage: "Legal", step: null, since: "2026-12-13T08:00:00Z", message: "Cannot resolve identifier 'fix_me'" };

afterEach(() => vi.unstubAllGlobals());

function draw(answer: (method: string) => Response) {
  const sent: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (r: Request) => {
      sent.push(`${r.method} ${new URL(r.url).pathname}`);
      return answer(r.method);
    }),
  );
  renderWithZm(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Attention clientId={CLIENT} />
    </QueryClientProvider>,
  );
  return sent;
}

test("#245: the owner reads the engine's message and retries; the section goes once nothing is stuck", async () => {
  let stuck = [STUCK];
  const sent = draw((method) => {
    if (method === "GET") return json(stuck);
    stuck = [];
    return new Response(null, { status: 204 });
  });
  const table = await screen.findByRole("table", { name: "Stuck cases" });
  expect(within(table).getByText("Cannot resolve identifier 'fix_me'")).toBeDefined();
  await userEvent.setup().click(within(table).getByRole("button", { name: "Retry MX-0007" }));
  await waitFor(() => expect(screen.queryByRole("heading", { name: "Needs attention" })).toBeNull());
  expect(sent).toContain(`POST /owner/clients/${CLIENT}/attention/i1/retry`);
});

test("#245: an engine that doesn't answer is said, not shown as nothing stuck", async () => {
  draw(() => json({ detail: "x" }, 502));
  expect(await screen.findByText("Couldn't check for stuck cases.")).toBeDefined();
});
