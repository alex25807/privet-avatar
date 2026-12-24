import { test, expect } from "@playwright/test";

test("user reaches video ready state", async ({ page }) => {
  await page.goto("/order");

  await page.getByRole("textbox").fill("Алексей");
  await page.getByRole("button", { name: "Продолжить" }).click();

  await page.getByRole("textbox").fill("День рождения");
  await page.getByRole("button", { name: "Продолжить" }).click();

  await page.getByRole("textbox").fill("Теплый и веселый");
  await page.getByRole("button", { name: "Продолжить" }).click();

  await page.getByRole("button", { name: /Серьезный ведущий/i }).click();
  await page.getByRole("button", { name: /Илья/i }).click();
  await page.getByRole("button", { name: "Продолжить" }).click();

  await page.getByRole("textbox").fill("Пожелай успехов и здоровья");
  await page.getByRole("button", { name: "Сгенерировать превью" }).click();

  await expect(page.getByRole("button", { name: "Нравится, сделать полный ролик" })).toBeVisible({
    timeout: 15000
  });
  await page.getByRole("button", { name: "Нравится, сделать полный ролик" }).click();
  await page.getByRole("button", { name: "Оплатить" }).click();

  await expect(page.getByText("Видео готово. Можно просмотреть, скачать и сделать новый заказ.")).toBeVisible({
    timeout: 30000
  });
});
