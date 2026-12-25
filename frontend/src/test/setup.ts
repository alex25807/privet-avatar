import "@testing-library/jest-dom";

if (typeof URL.createObjectURL !== "function") {
  URL.createObjectURL = () => "blob:mock-photo";
}
if (typeof URL.revokeObjectURL !== "function") {
  URL.revokeObjectURL = () => undefined;
}
