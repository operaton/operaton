import { Drawer, Modal } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeEach, expect, test, vi } from "vitest";
import { AppearanceMenu } from "./AppearanceMenu";
import { useMotionLevel } from "./motion";
import { expectNoAxeViolations } from "./test";
import { APPEARANCE_USER_KEY, DEFAULT_SCHEME_KEY, ZmProvider, useAppearance, type ZmClientLook } from "./ZmProvider";

function Probe() {
  const { accent, preset } = useAppearance();
  return <output data-testid="probe">{`${preset.key}:${accent}`}</output>;
}

function renderApp(client?: ZmClientLook, userId?: string) {
  return render(
    <ZmProvider env="test" client={client} userId={userId}>
      <AppearanceMenu />
      <Probe />
    </ZmProvider>,
  );
}

const scheme = () => document.documentElement.getAttribute("data-mantine-color-scheme");

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("data-mantine-color-scheme");
});

test("defaults to the quartz preset with the slate accent", () => {
  renderApp();
  expect(screen.getByTestId("probe").textContent).toBe("quartz:slate");
});

test("the client's default accent applies until the user picks one", () => {
  renderApp({ theme: "quartz", accent: "teal" });
  expect(screen.getByTestId("probe").textContent).toBe("quartz:teal");
});

test("the user's scheme and accent survive a reload and beat the client's default", async () => {
  const user = userEvent.setup();
  const first = renderApp({ accent: "teal" });
  await user.click(screen.getByRole("button", { name: "Appearance" }));
  await user.click(screen.getByRole("radio", { name: "Dark" }));
  await user.click(screen.getByRole("button", { name: "Accent: Copper" }));
  expect(scheme()).toBe("dark");
  expect(screen.getByTestId("probe").textContent).toBe("quartz:copper");
  expect(screen.getByRole("button", { name: "Accent: Copper" }).getAttribute("aria-pressed")).toBe("true");

  first.unmount();
  renderApp({ accent: "teal" });
  expect(screen.getByTestId("probe").textContent).toBe("quartz:copper");
  expect(scheme()).toBe("dark");
});

test("unknown preset and accent from the server fall back with a warning", () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  renderApp({ theme: "neon", accent: "chartreuse" });
  expect(screen.getByTestId("probe").textContent).toBe("quartz:slate");
  expect(warn).toHaveBeenCalled();
  warn.mockRestore();
});

test("a preview's look (S3-42) wins over the client's and the person's own, and isn't kept", () => {
  localStorage.setItem("zm:accent:anon", "copper");
  const client = { theme: "quartz", accent: "teal" };
  const { rerender } = render(
    <ZmProvider env="test" client={client} look={{ theme: "espresso", accent: "blue", scheme: "dark" }}>
      <Probe />
    </ZmProvider>,
  );
  expect(screen.getByTestId("probe").textContent).toBe("espresso:blue");
  expect(scheme()).toBe("dark");
  expect(localStorage.getItem(DEFAULT_SCHEME_KEY)).toBeNull();
  rerender(
    <ZmProvider env="test" client={client}>
      <Probe />
    </ZmProvider>,
  );
  expect(screen.getByTestId("probe").textContent).toBe("quartz:copper");
  expect(localStorage.getItem("zm:accent:anon")).toBe("copper");
});

test("the menu reports each pick, so the client app can save it for other devices (#93)", async () => {
  const user = userEvent.setup();
  const onAppearanceChange = vi.fn();
  render(
    <ZmProvider env="test" userId="user-a" onAppearanceChange={onAppearanceChange}>
      <AppearanceMenu />
    </ZmProvider>,
  );
  await user.click(screen.getByRole("button", { name: "Appearance" }));
  await user.click(screen.getByRole("radio", { name: "Dark" }));
  await user.click(screen.getByRole("button", { name: "Accent: Copper" }));
  expect(onAppearanceChange.mock.calls).toEqual([[{ color_scheme: "dark" }], [{ accent: "copper" }]]);
});

test("the appearance menu works from the keyboard and passes axe", async () => {
  const user = userEvent.setup();
  renderApp();
  await user.tab();
  expect(screen.getByRole("button", { name: "Appearance" })).toBe(document.activeElement);
  await user.keyboard("{Enter}");
  expect(screen.getByRole("radiogroup", { name: "Colour scheme" })).toBeDefined();
  await expectNoAxeViolations();
});

test("people sharing a browser keep their own appearance", async () => {
  const user = userEvent.setup();
  const asA = renderApp(undefined, "user-a");
  await user.click(screen.getByRole("button", { name: "Appearance" }));
  await user.click(screen.getByRole("radio", { name: "Dark" }));
  await user.click(screen.getByRole("button", { name: "Accent: Plum" }));
  expect(localStorage.getItem(APPEARANCE_USER_KEY)).toBe("user-a");
  asA.unmount();

  // B signs in on the same browser: system scheme and the default accent, not A's choices.
  const asB = renderApp(undefined, "user-b");
  expect(screen.getByTestId("probe").textContent).toBe("quartz:slate");
  expect(localStorage.getItem("zm:color-scheme:user-b")).toBeNull();
  expect(localStorage.getItem(APPEARANCE_USER_KEY)).toBe("user-b");
  asB.unmount();

  // A comes back: their choices return.
  renderApp(undefined, "user-a");
  expect(screen.getByTestId("probe").textContent).toBe("quartz:plum");
  expect(scheme()).toBe("dark");
});

test("switching user in place reloads that user's choices", async () => {
  const user = userEvent.setup();
  const view = renderApp(undefined, "user-a");
  await user.click(screen.getByRole("button", { name: "Appearance" }));
  await user.click(screen.getByRole("button", { name: "Accent: Teal" }));
  view.rerender(
    <ZmProvider env="test" userId="user-b">
      <Probe />
    </ZmProvider>,
  );
  expect(screen.getByTestId("probe").textContent).toBe("quartz:slate");
});

test("the theme gives every Modal and Drawer a named close button and no second page banner", async () => {
  render(
    <ZmProvider env="test">
      <header>Page</header>
      <Modal opened onClose={() => {}} title="A modal">
        Body
      </Modal>
      <Drawer opened onClose={() => {}} title="A drawer">
        Body
      </Drawer>
    </ZmProvider>,
  );
  expect(screen.getAllByRole("button", { name: "Close" })).toHaveLength(2);
  await expectNoAxeViolations();
});

test("a look starts in its own scheme until the person picks one (S3-38)", async () => {
  const user = userEvent.setup();
  const first = renderApp({ theme: "espresso" });
  expect(screen.getByTestId("probe").textContent).toBe("espresso:caramel");
  expect(scheme()).toBe("dark");
  expect(localStorage.getItem(DEFAULT_SCHEME_KEY)).toBe("dark"); // for the pre-paint script's next load
  await user.click(screen.getByRole("button", { name: "Appearance" }));
  await user.click(screen.getByRole("radio", { name: "Light" }));
  first.unmount();

  renderApp({ theme: "espresso" });
  expect(scheme()).toBe("light"); // the person's pick wins
});

test("a look that arrives after the first paint switches to its scheme", () => {
  const view = renderApp();
  expect(localStorage.getItem(DEFAULT_SCHEME_KEY)).toBeNull(); // no client look yet: nothing kept
  view.rerender(
    <ZmProvider env="test" client={{ theme: "linen" }}>
      <Probe />
    </ZmProvider>,
  );
  expect(screen.getByTestId("probe").textContent).toBe("linen:terracotta");
  expect(scheme()).toBe("light");
  expect(localStorage.getItem(DEFAULT_SCHEME_KEY)).toBe("light");
});

function Draft() {
  const [text, setText] = useState("");
  return <input aria-label="Draft" value={text} onChange={(event) => setText(event.currentTarget.value)} />;
}

test("a new default scheme from a ui refetch doesn't remount the app once the person has picked a scheme", async () => {
  const user = userEvent.setup();
  localStorage.setItem("zm:color-scheme:user-a", "light");
  const app = (theme: string) => (
    <ZmProvider env="test" client={{ theme }} userId="user-a">
      <Draft />
    </ZmProvider>
  );
  const view = render(app("quartz"));
  await user.type(screen.getByRole("textbox", { name: "Draft" }), "half filled");
  view.rerender(app("espresso")); // auto → dark
  expect(screen.getByRole<HTMLInputElement>("textbox", { name: "Draft" }).value).toBe("half filled");
  expect(scheme()).toBe("light"); // the person's pick still wins
});

test("picking a scheme doesn't remount the app on the next render", async () => {
  const user = userEvent.setup();
  const app = (theme: string) => (
    <ZmProvider env="test" client={{ theme }} userId="user-a">
      <AppearanceMenu />
      <Draft />
    </ZmProvider>
  );
  const view = render(app("espresso"));
  await user.type(screen.getByRole("textbox", { name: "Draft" }), "kept");
  await user.click(screen.getByRole("button", { name: "Appearance" }));
  await user.click(screen.getByRole("radio", { name: "Light" }));
  await user.keyboard("{Escape}");
  view.rerender(app("linen"));
  expect(screen.getByRole<HTMLInputElement>("textbox", { name: "Draft" }).value).toBe("kept");
  expect(scheme()).toBe("light");
});

test("signing out clears the pointer the pre-paint script reads", () => {
  localStorage.setItem(APPEARANCE_USER_KEY, "user-a");
  renderApp();
  expect(localStorage.getItem(APPEARANCE_USER_KEY)).toBeNull();
});

test("a look's motion level applies, and an explicit level overrides it (S3-37, S3-38)", () => {
  function Level() {
    return <output data-testid="motion">{useMotionLevel()}</output>;
  }
  const { rerender } = render(
    <ZmProvider env="test" client={{ theme: "midnight" }}>
      <Level />
    </ZmProvider>,
  );
  expect(screen.getByTestId("motion").textContent).toBe("expressive");
  rerender(
    <ZmProvider env="test" client={{ theme: "quartz" }}>
      <Level />
    </ZmProvider>,
  );
  expect(screen.getByTestId("motion").textContent).toBe("subtle");
  rerender(
    <ZmProvider env="test" client={{ theme: "midnight" }} motion="none">
      <Level />
    </ZmProvider>,
  );
  expect(screen.getByTestId("motion").textContent).toBe("none");
});
