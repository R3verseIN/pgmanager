import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

import { getConfig } from "./api";
import "./index.css";
import App from "./App";
import { setAppConfig } from "./lib/connection";

const rootElement = document.getElementById("root");
if (rootElement === null) {
  throw new Error("root element not found");
}
const root: HTMLElement = rootElement;

function render() {
  createRoot(root).render(
    <StrictMode>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </StrictMode>,
  );
}

// Load access configuration before rendering so connection strings reflect
// every enabled path. If the request fails, connection.ts falls back to the
// browser's own host.
void getConfig()
  .then(setAppConfig)
  .catch(() => undefined)
  .finally(render);
