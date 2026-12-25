import test from "node:test";
import assert from "node:assert/strict";
import {
  intent,
  tools,
  stale,
  summary,
  matches,
  discover,
  rank,
  dishQuery,
  requestedRestaurant,
} from "../app/agent.ts";
test("inclusive spending language is not a quantity", () => {
  const request = intent("2 pizzas, not more than ₹500");
  assert.deepEqual(request.budget, { amount: 500, comparison: "LTE" });
  assert.equal(request.quantity, 2);
  assert.equal(dishQuery(request.clean), "pizza");
  assert(!request.clean.includes("not"));
  assert(intent("do not order pizza").clean.includes("not"));
});
test("vegan requests require clarification even for vegetarian dishes", () => {
  const p = preferences("vegan dinner");
  assert.equal(p.unknown, "vegan");
  assert(!permitted({ ...item, allergens: [] }, p));
});
test("only eight commerce tools", () =>
  assert.deepEqual(tools, [
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
  ]));
test("multi turn quantities and strict budgets", () => {
  assert.equal(intent("make it two").quantity, 2);
  assert.equal(intent("make it two").action, "set");
  assert.equal(intent("add two or three").ambiguous, true);
  assert.equal(intent("South Indian under ₹500").filters.max_price, 499);
  assert.equal(intent("under 30 minutes").budget, undefined);
  assert.equal(intent("under 30 minutes").filters.max_eta_minutes, 30);
  assert.equal(intent("non-veg").filters.vegetarian, false);
  assert.equal(intent("add 2 D0001 within 700").quantity, 2);
  assert.equal(intent("swap paneer for something less spicy").action, "swap");
});
test("exact and ambiguous matches", () => {
  const rows = [
    { name: "Rava Upma", id: "D0003" },
    { name: "Rava Upma", id: "D0004" },
  ];
  assert.equal(matches(rows, "add two Rava Upma").length, 2);
  assert.deepEqual(matches(rows, "add 2 D0003"), rows.slice(0, 1));
  assert.equal(matches(rows, "D00030").length, 0);
});
test("cart version and total invalidate preview", () => {
  const cart = { id: "a", version: 1, total: 500 };
  assert(!stale(cart, { ...cart }));
  for (const delta of [
    { id: "b" },
    { version: 2 },
    { total: 600 },
    { blocked_reason: "Diet conflict" },
    { effective_budget: 0 },
  ])
    assert(stale(cart, { ...cart, ...delta }));
});
test("chat cannot authorize and traces omit credentials", () => {
  for (const s of ["yes", "place order", "approve"])
    assert.equal(intent(s).action, "confirm");
  assert.equal(
    summary("preview_order", {
      confirmation_id: "private",
      review_url: "private",
    }),
    "Preview ready",
  );
});
test("live dish search ranks relevant menus and excludes blocked items", async () => {
  const r = [
    { id: "R002", cuisine: "Chinese" },
    { id: "R001", cuisine: "South Indian" },
  ];
  const q = dishQuery("I want a dosa");
  assert.equal(rank(r, q)[0].id, "R001");
  const calls = [],
    out = [];
  for await (const result of discover(r, q, async (id) => {
    calls.push(id);
    return {
      dishes: [
        {
          name: "Dosa",
          allergens: [],
          id: "D0001",
          blocked_reason: id === "R001" ? null : "closed",
        },
      ],
    };
  }))
    out.push(result);
  assert.equal(out.length, 1);
  assert.equal(out[0].r.id, "R001");
  assert.equal(calls.length, 2);
});
test("on-device advice streams without exposing profile or invoking actions", async () => {
  const { recommend } = await import("../app/agent.ts");
  let destroyed = false;
  const model = {
    availability: async () => "available",
    create: async () => ({
      destroy: () => {
        destroyed = true;
      },
      async *promptStreaming(prompt) {
        assert(!prompt.includes("hidden"));
        yield "Less ";
        yield "spicy.";
      },
    }),
  };
  const out = [];
  for await (const x of recommend(
    [
      {
        id: "D0001",
        name: "hidden",
        allergens: [],
        blocked_reason: null,
        price: 343,
        spice_level: 4,
      },
    ],
    model,
  ))
    out.push(x);
  assert.equal(out.length, 3);
  assert(destroyed);
});
test("preserve restaurant identity and dish qualifiers", async () => {
  assert.equal(
    requestedRestaurant("Order from Ocean House 42, please"),
    "Ocean House 42",
  );
  assert.equal(dishQuery("prawn curry"), "prawn curry");
  const q = dishQuery("egg fried rice please");
  assert.equal(q, "egg fried rice");
  const results = [];
  for await (const item of discover(
    [{ id: "R001", cuisine: "Chinese" }],
    q,
    async () => ({
      dishes: [
        { name: "Fried Rice" },
        { name: "Egg Fried Rice", blocked_reason: "Allergen conflict" },
      ],
    }),
  ))
    results.push(item);
  assert.deepEqual(results, []);
});
import {
  constrain,
  preferences,
  permitted,
  remaining,
  shortlist,
  qualifies,
} from "../app/agent.ts";
const item = {
  name: "Paneer Biryani",
  price: 135,
  blocked_reason: null,
  veg_type: "veg",
  allergens: ["dairy"],
  prep_minutes: 10,
  spice_level: 4,
};
test("follow-up searches keep exclusions and separate named venues from limits", () => {
  const next = constrain(
    preferences("show more"),
    preferences("vegetarian without milk"),
  );
  assert(next.veg);
  assert(!permitted(item, next));
  assert.equal(requestedRestaurant("from Cafe 21 under 500"), "Cafe 21");
  assert(preferences("I have an allergy").unknown);
});
test("profile and conversational exclusions intersect", () => {
  const p = preferences("vegetarian without dairy", {
    diet: "veg",
    allergens: ["soy"],
  });
  for (const allergens of [
    ["soy"],
    ["dairy"],
    null,
    undefined,
    ["unknown"],
    ["egg", null],
  ])
    assert(!permitted({ ...item, allergens }, p));
  assert(permitted({ ...item, allergens: [] }, p));
  assert(!permitted(item, preferences("without celery")));
  assert(!permitted(item, preferences("Jain without onion/garlic")));
  assert(
    permitted(
      { ...item, jain_friendly: true },
      preferences("without onion and garlic"),
    ),
  );
});
test("quantity, cart and strict caps compose with ETA and spice", () => {
  const cart = { effective_budget: 400, total: 30 };
  const menu = {
    dishes: [item, { ...item, prep_minutes: 12 }, { ...item, spice_level: 1 }],
  };
  const choices = (amount) =>
    shortlist(
      menu,
      { eta_minutes: 25 },
      preferences("spicy"),
      remaining(cart, { comparison: "LT", amount }),
      2,
      26,
    );
  assert.deepEqual(choices(301), [item]);
  assert.deepEqual(choices(300), []);
  assert.equal(remaining({ ...cart, effective_budget: 0 }), -30);
  assert.equal(intent("2 meals in 25 minutes under 300").quantity, 2);
});
test("ingredient and dish tokens must match together", () => {
  assert(qualifies(item, dishQuery("paneer biryanis")));
  assert(!qualifies(item, dishQuery("chicken biryani")));
  assert(!qualifies({ name: "Eggplant Fried Rice" }, "egg fried rice"));
  assert.equal(intent("dessert").filters.cuisine, "Desserts");
});
test("discovery continues beyond conflicting offers", async () => {
  const out = [];
  for await (const x of discover(
    [{ id: "one" }, { id: "two" }],
    "biryani",
    async (id) => ({
      dishes: [id === "one" ? item : { ...item, allergens: [] }],
    }),
    (m) => m.dishes.filter((d) => permitted(d, preferences("dairy-free"))),
  ))
    out.push(x.r.id);
  assert.deepEqual(out, ["two"]);
});
