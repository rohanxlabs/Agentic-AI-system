import assert from "node:assert/strict";
import test from "node:test";
import { appendForwardedFor } from "../src/lib/forwarded-for.mjs";

test("adds client IP after an existing forwarded chain", () => {
  assert.equal(appendForwardedFor("198.51.100.2, 10.0.0.1", "203.0.113.7"), "198.51.100.2, 10.0.0.1, 203.0.113.7");
});

test("handles missing and blank forwarding headers", () => {
  assert.equal(appendForwardedFor(null, "203.0.113.7"), "203.0.113.7");
  assert.equal(appendForwardedFor("  ", null), null);
});
