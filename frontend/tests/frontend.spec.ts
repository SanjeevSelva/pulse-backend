import { test, expect } from "@playwright/test";

test("shows one active game and binds alerts to it", async ({ page }) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "One game. Every moment." }),
  ).toBeVisible();
  await expect(page.locator(".featured")).toHaveCount(1);
  await expect(page.locator(".featured")).toContainText("Arsenal");
  await expect(page.locator(".featured")).toContainText("Chelsea");
  await expect(page.getByLabel("Search matches")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Following", exact: true }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Create alert", exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText("Arsenal vs Chelsea");
  await expect(page.getByRole("dialog").getByRole("combobox")).toHaveCount(1);
  await page.keyboard.press("Escape");
});

test("does not surface alert preferences for a different game", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem(
      "pulse-single-game-rules",
      JSON.stringify([
        {
          id: "old-game",
          matchId: "rma-bar",
          event: "Goal scored",
          enabled: true,
        },
      ]),
    ),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "My alerts", exact: true }).click();
  await expect(page.locator(".rule")).toHaveCount(0);
});

test("creates, edits, pauses, persists, and deletes alert preferences", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Create alert", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toHaveAccessibleName("Create an alert");
  await dialog.getByRole("button", { name: "Save alert preference" }).click();
  await page.getByRole("button", { name: "My alerts", exact: true }).click();
  await expect(page.locator(".rule")).toHaveCount(1);
  await page.getByRole("button", { name: "Create alert", exact: true }).click();
  await dialog.getByRole("button", { name: "Save alert preference" }).click();
  await expect(dialog.getByRole("alert")).toContainText(
    "already has that alert",
  );
  await page.keyboard.press("Escape");
  await page
    .getByRole("button", { name: "Edit Goal scored for Arsenal vs Chelsea" })
    .click();
  await dialog.getByLabel("Notify me when").selectOption("Half-time");
  await dialog.getByRole("button", { name: "Save alert preference" }).click();
  await page.getByRole("switch").click();
  await expect(page.getByRole("switch")).not.toBeChecked();
  await page.reload();
  await page.getByRole("button", { name: "My alerts", exact: true }).click();
  await expect(page.getByRole("switch")).not.toBeChecked();
  await expect(page.locator(".rule")).toContainText("Half-time");
  await page
    .getByRole("button", { name: "Delete Half-time for Arsenal vs Chelsea" })
    .click();
  await expect(page.locator(".rule")).toHaveCount(0);
});

test("notification denial falls back to the inbox without breaking the page", async ({
  page,
}) => {
  // Simulate denial so this test never asks for OS notification permissions.
  await page.addInitScript(() =>
    Object.defineProperty(window, "Notification", {
      configurable: true,
      value: class {
        static permission = "denied";
      },
    }),
  );
  await page.goto("/");
  await page
    .getByRole("button", { name: "Send test notification", exact: true })
    .click();
  await expect(page.getByRole("status")).toContainText(
    "Test added to your inbox",
  );
  await page
    .getByRole("button", { name: "Open notifications, 1 messages" })
    .click();
  await expect(page.getByRole("dialog")).toContainText(
    "Pulse · Test notification",
  );
  await page.getByRole("button", { name: "Clear inbox" }).click();
  await expect(page.getByRole("dialog")).toContainText("No notifications yet");
});

test("handles malformed saved preferences and fits the viewport", async ({
  page,
}, testInfo) => {
  await page.addInitScript(() => {
    localStorage.setItem("pulse-single-game-rules", '[{"invalid":true}]');
  });
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "One game. Every moment." }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: testInfo.outputPath("dashboard.png"),
    fullPage: true,
  });
  expect(errors).toEqual([]);
});
