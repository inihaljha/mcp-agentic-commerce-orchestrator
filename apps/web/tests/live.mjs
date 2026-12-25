// Opt in with TWIGGY_TEST_URL against a disposable local app.
import test from "node:test";
import assert from "node:assert/strict";
const origin = process.env.TWIGGY_TEST_URL;
test(
  "MCP live cart, rejection, review handoff and redaction",
  { skip: !origin },
  async () => {
    assert.match(origin, /^http:\/\/(localhost:3000|127\.0\.0\.1:\d+)$/);
    const cookies = new Map();
    async function call(action, args = {}, expected = 200) {
      const res = await fetch(origin + "/api", {
        method: "POST",
        headers: {
          origin,
          "Content-Type": "application/json",
          cookie: Array.from(cookies.entries())
            .map(([k, v]) => k + "=" + v)
            .join("; "),
        },
        body: JSON.stringify({ action, args }),
      });
      for (const h of res.headers.getSetCookie()) {
        const [k, v] = h.split(";")[0].split("=");
        if (v) assert.match(h, /HttpOnly/i);
        cookies.set(k, v);
      }
      const body = await res.json();
      assert.equal(res.status, expected);
      assert(!("token" in body) && !("confirmation_id" in body));
      return body;
    }
    await call("view_cart", {}, 401);
    await call("guest", {
      city: "Bengaluru",
      diet: "veg",
      budget: 1000,
      allergens: [],
    });
    const initial = await call("view_cart");
    const line = {
      dish_id: "D0001",
      quantity: 1,
      expected_cart_version: initial.version,
    };
    const cart = await call("add_to_cart", line);
    assert.equal(cart.total, 343);
    await call("add_to_cart", line, 409);
    assert.deepEqual(await call("view_cart"), cart);
    const preview = await call("preview_order", {
      expected_cart_version: cart.version,
    });
    assert.equal(new URL(preview.review_url).pathname, "/review");
    assert.equal(preview.cart.total, 343);
    await call("place_order", { review_url: "wrong" }, 409);
    await call("place_order", { review_url: preview.review_url }, 409);
    const empty = await call("add_to_cart", {
      dish_id: "D0001",
      operation: "remove",
    });
    assert.equal(empty.total, 0);
    await call("place_order", { review_url: preview.review_url }, 409);
    await call("logout");
    await call("view_cart", {}, 401);
  },
);
