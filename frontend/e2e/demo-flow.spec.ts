import { expect, test } from "@playwright/test";

test("flujo demo: solicitud, revision HITL y plan verificado", async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") {
      consoleErrors.push(message.text());
    }
  });

  await page.goto("/", { waitUntil: "networkidle" });
  await page.getByLabel("Solicitud").fill("Plan vegano de 1800 kcal para la semana.");
  await page.getByRole("button", { name: "Continuar en modo demo" }).click();

  await expect(page.getByText("Revisa el perfil")).toBeVisible();
  await expect(page.getByText("Perfil de demostracion")).toBeVisible();
  await page.getByRole("button", { name: "Confirmar y generar plan" }).click();

  await expect(page.getByText("Plan verificado")).toBeVisible({ timeout: 180_000 });
  await expect(page.getByText("Verificacion: PASS")).toBeVisible();
  await expect(page.getByText("Solver: optimal")).toBeVisible();
  await expect(page.getByRole("button", { name: "Reverificar plan" })).toBeVisible();

  await page.getByRole("button", { name: "Reverificar plan" }).click();
  await expect(page.getByText("Verificacion: PASS")).toBeVisible();
  expect(consoleErrors).toEqual([]);
});
