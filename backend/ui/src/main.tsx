import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

import { getConfig } from "./api/generated";
import "./index.css";
import App from "./App";
import { setAppConfig } from "./lib/connection";

const rootElement = document.getElementById("root");
if (rootElement === null) {
  throw new Error("root element not found");
}
const root: HTMLElement = rootElement;

// Config is public and always present. Do not render until it loads; a failure
// surfaces instead of silently producing wrong connection strings.
void getConfig().then((config) => {
  setAppConfig(config);
  createRoot(root).render(
    <StrictMode>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </StrictMode>,
  );
});
