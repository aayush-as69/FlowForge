import assert from "node:assert/strict";
import { test } from "node:test";
import { apiBase } from "./api-base.js";

test("health probes the colocated API by default, on the configured port", () => {
  assert.equal(apiBase({}), "http://127.0.0.1:8000");
  assert.equal(apiBase({ FLOWFORGE_API_PORT: "9000" }), "http://127.0.0.1:9000");
});

test("a split deployment probes the external API, without a trailing slash", () => {
  assert.equal(apiBase({ FLOWFORGE_API_URL: "https://api.example.com/", FLOWFORGE_API_PORT: "9000" }), "https://api.example.com");
});
