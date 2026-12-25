import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { LandingPage } from "../pages/LandingPage";

describe("LandingPage", () => {
  it("renders key landing sections", () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    );

    expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    expect(screen.getByText("Как это работает")).toBeInTheDocument();
    expect(screen.getByText("Частые вопросы")).toBeInTheDocument();
    expect(screen.getByText("490 ₽")).toBeInTheDocument();
  });
});
