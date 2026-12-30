import test from "node:test";
import assert from "node:assert/strict";
import { receiveCode, sendCode } from "../src/handoff.ts";

const signal = () => new AbortController().signal;

test("the sign-in tab hands back the code for this attempt once", async () => {
  const received = receiveCode("handoff-once", "expected", signal());
  sendCode("handoff-once", new URLSearchParams("state=expected&code=first"));
  assert.equal(await received, "first");
});

test("a failed or unrelated callback does not complete sign-in", async () => {
  for (const query of [
    "state=other&code=sample",
    "state=expected",
    "state=expected&code=",
    "state=expected&code=sample&error=access_denied",
  ]) {
    const received = receiveCode("handoff-failed", "expected", signal());
    sendCode("handoff-failed", new URLSearchParams(query));
    await assert.rejects(received, /did not complete/, query);
  }
});

test("cancelling stops waiting for the sign-in tab", async () => {
  const controller = new AbortController();
  const received = receiveCode("handoff-stop", "expected", controller.signal);
  controller.abort();
  await assert.rejects(received, /cancelled/);
  await assert.rejects(
    receiveCode("handoff-stop", "expected", controller.signal),
    /cancelled/,
  );
});
