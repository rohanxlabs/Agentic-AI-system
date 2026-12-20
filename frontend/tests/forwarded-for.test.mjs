import assert from "node:assert/strict";
import test from "node:test";
import { trustedForwardedFor } from "../src/lib/forwarded-for.mjs";

test("overwrites a spoofed forwarded chain with the platform client IP", () => {
  const headers = new Headers({
    "x-forwarded-for": "198.51.100.2, 10.0.0.1",
    "x-real-ip": "203.0.113.7",
  });
  headers.set("x-forwarded-for", trustedForwardedFor(headers.get("x-real-ip")));
  assert.equal(headers.get("x-forwarded-for"), "203.0.113.7");
});

test("handles missing and blank platform client IP", () => {
  assert.equal(trustedForwardedFor("203.0.113.7"), "203.0.113.7");
  assert.equal(trustedForwardedFor("  "), null);
  assert.equal(trustedForwardedFor(null), null);
});
