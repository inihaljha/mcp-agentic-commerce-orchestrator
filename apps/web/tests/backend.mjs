import test from "node:test";
import assert from "node:assert/strict";
import { setTimeout as sleep } from "node:timers/promises";
import { backend, timeoutMs } from "../app/api/backend.ts";

test("free deployment permits a response after the former 15-second deadline", async () => {
  assert.throws(() => timeoutMs("invalid"));
  const response = await backend(
    "profile",
    "",
    {},
    async (_, { signal }) => {
      await sleep(15100, undefined, { signal });
      return new Response("ready");
    },
    timeoutMs("90000"),
  );
  assert.equal(await response.text(), "ready");
});

test("one retry for a transient pure read only", async () => {
  let calls = 0;
  const response = await backend(
    "get_menu",
    "",
    {},
    async () => new Response(null, { status: ++calls === 1 ? 503 : 200 }),
  );
  assert.equal(response.status, 200);
  assert.equal(calls, 2);
});

test("ambiguous timeouts and gateway errors never replay mutations", async () => {
  for (const action of [
    "signup",
    "login",
    "guest",
    "logout",
    "address",
    "add_to_cart",
    "preview_order",
    "place_order",
    "cancel_order",
    "approve",
    "track_order",
    "view_cart",
  ]) {
    let calls = 0;
    await assert.rejects(
      backend(
        action,
        "",
        {},
        async (_, { signal }) => {
          calls++;
          await sleep(1000, undefined, { signal });
        },
        10,
      ),
      { name: "AbortError" },
    );
    assert.equal(calls, 1);
    const response = await backend(action, "", {}, async () => {
      calls++;
      return new Response(null, { status: 504 });
    });
    assert.equal(response.status, 504);
    assert.equal(calls, 2);
  }
});
