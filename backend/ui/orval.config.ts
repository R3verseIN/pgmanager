import { defineConfig } from "orval";

export default defineConfig({
  pgmanager: {
    input: {
      target: "./openapi.json",
    },
    output: {
      mode: "single",
      client: "fetch",
      target: "./src/api/generated.ts",
      schemas: {
        path: "./src/api/generated.schemas.ts",
        type: "typescript",
        mode: "single",
      },
      urlEncodeParameters: true,
      override: {
        fetch: {
          forceSuccessResponse: true,
          includeHttpResponseReturnType: false,
        },
      },
    },
  },
});
