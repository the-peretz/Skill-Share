import test from "node:test";
import assert from "node:assert/strict";
import { deviceApproval } from "../src/device.ts";

test("only checked permissions for the current MCP device are granted", () => {
  const fields = new FormData();
  const base = { user_code: "ABC", audience: "mcp" };
  assert.deepEqual(deviceApproval("mcp", " ABC ", fields), {
    ...base,
    scopes: [],
  });
  fields.append("scope", "author");
  fields.append("scope", "reviewer");
  assert.deepEqual(deviceApproval("mcp", "ABC", fields), {
    ...base,
    scopes: ["author", "reviewer"],
  });
  assert.deepEqual(deviceApproval("cli", "ABC", fields), {
    ...base,
    audience: "cli",
  });
});
