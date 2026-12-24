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
});
