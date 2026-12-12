import "@fontsource-variable/plus-jakarta-sans";
import "./styles/tokens.css";
import "./styles/global.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { initApiClient } from "./api/client";

// Read the session token from the address once, before anything calls the API.
initApiClient(window.location.href);

const container = document.getElementById("root");
if (container === null) {
  throw new Error("Missing #root element in index.html");
}

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
