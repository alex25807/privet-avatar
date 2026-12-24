import { Route, Routes } from "react-router-dom";
import { LandingPage } from "./pages/LandingPage";
import { OrderWizardPage } from "./pages/OrderWizardPage";

export const App = () => (
  <Routes>
    <Route path="/" element={<LandingPage />} />
    <Route path="/order" element={<OrderWizardPage />} />
  </Routes>
);
