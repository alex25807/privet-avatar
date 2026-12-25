import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { OrderWizardPage } from "../pages/OrderWizardPage";

describe("OrderWizardPage", () => {
  it("moves between wizard steps", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <OrderWizardPage />
      </MemoryRouter>
    );

    await user.type(screen.getByRole("textbox"), "Анна");
    await user.click(screen.getByRole("button", { name: "Продолжить" }));

    expect(await screen.findByRole("heading", { name: "Какой повод?" })).toBeInTheDocument();
  });

  it("shows validation by disabled submit button for empty value", async () => {
    render(
      <MemoryRouter>
        <OrderWizardPage />
      </MemoryRouter>
    );
    const button = screen.getByRole("button", { name: "Продолжить" });
    expect(button).toBeDisabled();
  });

  it("shows seasonal characters and custom photo in the catalog", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <OrderWizardPage />
      </MemoryRouter>
    );

    await user.click(screen.getByRole("button", { name: "Другу / подруге" }));
    await user.click(screen.getByRole("button", { name: "Продолжить" }));
    await user.click(await screen.findByRole("button", { name: "Новый год" }));
    await user.click(screen.getByRole("button", { name: "Продолжить" }));
    await user.click(await screen.findByRole("button", { name: /Теплое и трогательное/i }));
    await user.click(screen.getByRole("button", { name: "Продолжить" }));

    expect(await screen.findByText("Дед Мороз")).toBeInTheDocument();
    expect(screen.getByText("Снегурочка")).toBeInTheDocument();
    expect(screen.getByText("Праздничный кот")).toBeInTheDocument();
    expect(screen.getByText("Торжественный ведущий")).toBeInTheDocument();
    expect(screen.getByText("Весенняя муза")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Своё фото/ })).toBeInTheDocument();
  });
});
