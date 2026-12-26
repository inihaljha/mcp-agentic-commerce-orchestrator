"use client";
import { useState, useEffect, useRef, useCallback, FormEvent } from "react";
import {
  ArrowUp,
  ArrowUpRight,
  ShoppingBag,
  MapPin,
  Plus,
  Minus,
  X,
  Leaf,
  ShieldCheck,
  ChevronRight,
  Trash2,
  Star,
  Terminal,
  UserRound,
  Salad,
  Soup,
  CakeSlice,
  LoaderCircle,
} from "lucide-react";
import {
  Cart,
  Dish,
  Menu,
  Restaurant,
  intent,
  matches,
  stale,
  summary,
  Budget,
  discover,
  preferences,
  constrain,
  permitted,
  remaining,
  shortlist,
  qualifies,
  rank,
  dishQuery,
  requestedRestaurant,
  recommend,
} from "./agent";

type Profile = {
  diet: string;
  allergens: string[];
  city: string;
  budget: number | null;
};
type Preview = {
  cart: Cart;
  destination: { address_text: string; city: string };
  eta_minutes: number;
  expires_at: string;
  review_url: string;
  requires_second_confirmation: boolean;
};
type Order = { order_id: string; status: string; eta_minutes: number };
type Trace = { name: string; args: string; result: string; status: string };
type Entry = { user?: boolean; text: string };
type Mode = "guest" | "login" | "signup" | "address";
async function api<T>(action: string, args: object = {}): Promise<T> {
  const res = await fetch("/api", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, args }),
  });
  const data = await res.json();
  if (!res.ok) throw Error(data.error || "Please try again.");
  return data;
}
const prompts = [
  ["South Indian under ₹500", Soup],
  ["Find healthy food", Salad],
  ["Show me desserts", CakeSlice],
] as const;
function Genie() {
  return (
    <svg viewBox="0 0 190 152" width="176" aria-hidden="true">
      <ellipse cx="96" cy="141" rx="49" ry="6" fill="#e7e1cf" />
      <g
        stroke="#123f32"
        strokeWidth="3"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path
          d="M45 97Q21 103 20 79Q14 68 20 65Q25 63 27 72L31 60Q37 52 39 60L36 74Q44 63 47 72Q48 84 39 87Z"
          fill="#8fca83"
        />
        <path
          d="M148 89Q163 89 157 77Q151 64 161 65Q169 68 168 77Q177 73 178 82Q177 105 144 106"
          fill="#8fca83"
        />
        <path
          d="M55 49Q95 33 137 50Q163 80 147 112Q134 139 95 136Q54 135 42 107Q31 77 55 49Z"
          fill="#a9de95"
        />
        <path
          d="M56 55Q55 37 46 36C25 11 63 2 73 17C84 -4 111 -1 119 17C142 -1 164 25 139 39L134 56Q98 48 56 55"
          fill="#fffdf5"
        />
        <path d="M76 44L72 34M114 43L118 33" fill="none" />
        <path
          d="M64 121Q95 136 128 120L126 132Q96 147 66 133Z M94 138L110 147L114 137"
          fill="#ff7442"
        />
        <path d="M80 93Q94 112 110 93" fill="none" />
      </g>
      <g fill="#133f32">
        <ellipse cx="70" cy="80" rx="5" ry="8" />
        <ellipse cx="120" cy="80" rx="5" ry="8" />
      </g>
      <g fill="#fc986e">
        <ellipse cx="59" cy="93" rx="9" ry="5" />
        <ellipse cx="131" cy="93" rx="9" ry="5" />
      </g>
      <path
        fill="#fa733b"
        d="M15 25Q17 41 30 41Q16 43 15 57Q13 43 0 41Q14 39 15 25M175 19Q177 32 189 32Q176 34 175 47Q173 34 161 32Q173 31 175 19"
      />
    </svg>
  );
}
export default function Home() {
  const [profile, setProfile] = useState<Profile>(),
    [mode, setMode] = useState<Mode>(),
    [guest, setGuest] = useState(false),
    [busy, setBusy] = useState("Connecting"),
    [error, setError] = useState(""),
    [input, setInput] = useState(""),
    [messages, setMessages] = useState<Entry[]>([]),
    [traces, setTraces] = useState<Trace[]>([]),
    [cart, setCart] = useState<Cart>(),
    [shop, setShop] = useState(""),
    [menu, setMenu] = useState<Menu>(),
    [rows, setRows] = useState<Restaurant[]>([]),
    [dishes, setDishes] = useState<Dish[]>([]),
    [preview, setPreview] = useState<Preview>(),
    [handoff, setHandoff] = useState(false),
    [order, setOrder] = useState<Order>(),
    [drawer, setDrawer] = useState(false),
    [showTrace, setShowTrace] = useState(false);
  const [waking, setWaking] = useState(false);
  useEffect(() => {
    if (!busy) return;
    const timer = setTimeout(() => setWaking(true), 4000);
    return () => {
      clearTimeout(timer);
      setWaking(false);
    };
  }, [busy]);
  const waiting = waking
    ? "Twiggy may be waking up. Please wait and avoid submitting again."
    : busy;
  const [alternatives, setAlternatives] = useState<Restaurant[]>([]);
  const criteria = useRef(preferences(""));
  const selection = useRef(new Map<string, Set<string>>());
  const requestedQty = useRef(1);
  const log = useRef<HTMLDivElement>(null),
    pending = useRef(""),
    budget = useRef<Budget | undefined>(undefined),
    last = useRef(""),
    lock = useRef(false);
  const say = (text: string, user = false) =>
    setMessages((old) => [...old, { text, user }]);
  const tool = useCallback(
    async <T,>(name: string, args: object = {}): Promise<T> => {
      const trace = {
        name,
        args:
          name === "place_order"
            ? "Approved preview reference"
            : JSON.stringify(args),
        result: "Waiting",
        status: "pending",
      };
      setTraces((t) => [trace, ...t.slice(0, 49)]);
      function finish(status: string, result: string) {
        setTraces((t) =>
          t.map((x) => (x === trace ? { ...x, status, result } : x)),
        );
      }
      try {
        const value = await api<T>(name, args);
        finish("success", summary(name, value as Record<string, unknown>));
        return value;
      } catch (e) {
        finish("failed", (e as Error).message);
        throw e;
      }
    },
    [],
  );
  const sync = useCallback(async () => {
    const c = await tool<Cart>("view_cart");
    setCart(c);
    setPreview((p) => (p && stale(p.cart, c) ? undefined : p));
    if (c.restaurant_id) {
      const m = await tool<Menu>("get_menu", {
        restaurant_id: c.restaurant_id,
      });
      setShop(m.restaurant.name);
    } else setShop("");
    return c;
  }, [tool]);
  useEffect(() => {
    let live = true;
    api<Profile>("profile")
      .then(async (p) => {
        if (live) {
          setProfile(p);
          setGuest(sessionStorage.getItem("guest") === "1");
          await sync();
        }
      })
      .catch(() => {})
      .finally(() => {
        if (live) setBusy("");
      });
    return () => {
      live = false;
    };
  }, [sync]);
  useEffect(() => {
    if (!profile) return;
    function refresh() {
      if (!lock.current && document.visibilityState === "visible") {
        lock.current = true;
        sync()
          .catch((e) => setError(e.message))
          .finally(() => {
            lock.current = false;
          });
      }
    }
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, [profile, sync]);
  useEffect(() => {
    const l = log.current;
    if (l) {
      const start = l.querySelector<HTMLElement>(".row");
      l.scrollTop = start
        ? Math.max(0, start.offsetTop - l.offsetTop - 90)
        : l.scrollHeight;
    }
  }, [messages, preview, order]);
  async function run(fn: () => Promise<void>, label = "Checking with Genie") {
    if (lock.current) return;
    lock.current = true;
    setBusy(label);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
      if (profile) await sync().catch(() => {});
    } finally {
      setBusy("");
      lock.current = false;
    }
  }
  async function auth(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const get = (k: string) => String(data.get(k) || "");
    await run(async () => {
      if (mode === "address") {
        await api("address", {
          address_text: get("address"),
          lat: Number(get("lat")),
          lng: Number(get("lng")),
          city: profile?.city,
          is_default: true,
        });
        setPreview(undefined);
        setMode(undefined);
        await sync();
        say("Delivery address saved. You can preview your order now.");
        return;
      }
      const args = {
        city: get("city"),
        diet: get("diet"),
        budget: get("budget") ? Number(get("budget")) : 4000,
        allergens: data.getAll("allergen"),
      };
      const credentials = { email: get("email"), password: get("password") };
      await api(
        mode!,
        mode === "guest"
          ? args
          : mode === "login"
            ? credentials
            : { ...args, ...credentials },
      );
      sessionStorage.setItem("guest", mode === "guest" ? "1" : "0");
      setGuest(mode === "guest");
      const active = await api<Profile>("profile");
      setProfile(active);
      setMode(mode === "signup" ? "address" : undefined);
      const c = await sync();
      if (pending.current && mode !== "signup") {
        const q = pending.current;
        pending.current = "";
        await chat(q, c, active);
      }
    }, "Opening your table");
  }
  async function choose(id: string, c = cart) {
    const m = await tool<Menu>("get_menu", { restaurant_id: id });
    const ids = selection.current.get(id);
    const list = m.dishes.filter(
      (d) =>
        (!ids || ids.has(d.id)) &&
        permitted(d, criteria.current) &&
        d.price * requestedQty.current <= remaining(c, budget.current),
    );
    setMenu(m);
    setRows([]);
    setAlternatives([]);
    setDishes(list);
    say(
      list.length
        ? m.restaurant.name + " · Choose a dish. Each + adds one."
        : "No verified eligible dish on this menu within your remaining budget.",
    );
  }
  async function edit(
    d: Dish,
    operation: "add" | "set" | "remove",
    quantity = 1,
    c = cart,
  ) {
    if (!c) return;
    const previous = c.items.find((i) => i.dish.id === d.id);
    if (
      operation !== "remove" &&
      !(operation === "set" && previous && quantity < previous.quantity)
    ) {
      if (!permitted(d, criteria.current)) {
        say("I can't verify this item against your restrictions.");
        return;
      }
      if (
        d.price * quantity >
        remaining(c, budget.current) +
          (operation === "set" ? (previous?.subtotal ?? 0) : 0)
      ) {
        say("That quantity would exceed your remaining budget.");
        return;
      }
    }
    const updated = await tool<Cart>("add_to_cart", {
      operation,
      dish_id: d.id,
      ...(operation === "remove" ? {} : { quantity }),
      expected_cart_version: c.version,
      ...(operation === "add" ? { request_budget: budget.current } : {}),
    });
    setCart(updated);
    setDishes((old) => old.filter((x) => x.price <= remaining(updated)));
    setPreview(undefined);
    setHandoff(false);
    last.current = d.id;
    budget.current = undefined;
    if (updated.restaurant_id && menu?.restaurant.id === updated.restaurant_id)
      setShop(menu.restaurant.name);
    else if (updated.restaurant_id) await sync();
    say(
      operation === "remove"
        ? d.name + " removed."
        : d.name +
            " · " +
            updated.items.find((i) => i.dish.id === d.id)?.quantity +
            " in your cart. Total ₹" +
            updated.total +
            ".",
    );
  }
  async function inspect(c = cart) {
    if (!c?.items.length) {
      say("Add a dish first.");
      return;
    }
    setDrawer(false);
    setPreview(undefined);
    setHandoff(false);
    const p = await tool<Preview>("preview_order", {
      expected_cart_version: c.version,
      request_budget: budget.current,
    });
    budget.current = undefined;
    setPreview(p);
    setCart(p.cart);
    setDishes([]);
    setRows([]);
    say("Check the items and delivery details before continuing.");
  }
  async function chat(text: string, c = cart, active = profile) {
    if (/Bearer\s+|[A-Za-z0-9_-]{43,}/i.test(text)) {
      setInput("");
      setError("Keep credentials out of chat. Use Sign in instead.");
      return;
    }
    if (!profile && !c) {
      pending.current = text;
      setMode("guest");
      return;
    }
    setInput("");
    say(text, true);
    const q = intent(text);
    if (
      /^(recommend|suggest|compare|help me choose|cheapest)[?.!]?$/i.test(
        text,
      ) &&
      dishes.length
    ) {
      let answer = "";
      say("");
      for await (const chunk of recommend(
        dishes.filter(
          (d) =>
            permitted(d, criteria.current) &&
            d.price <= remaining(c, budget.current),
        ),
      )) {
        answer += chunk;
        const text = answer;
        setMessages((old) => [...old.slice(0, -1), { text }]);
      }
      return;
    }
    if (/\b(don't|dont|not(?! spicy)|never|instead of)\b/i.test(q.clean)) {
      say(
        "I won’t change your order. Check your dietary profile and the dish’s allergen list before choosing.",
      );
      return;
    }
    const ref = text.match(/\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b/i);
    if (ref) {
      setOrder(await tool<Order>("track_order", { order_id: ref[0] }));
      return;
    }
    if (q.action === "confirm") {
      say(
        "Use Preview order, then confirm on the review card. Chat cannot authorize payment.",
      );
      return;
    }
    const named = requestedRestaurant(text);
    const request = named
      ? intent(text.toLowerCase().replace("from " + named.toLowerCase(), ""))
          .clean
      : q.clean;
    const pref = constrain(preferences(request, active), criteria.current);
    if (pref.unknown) {
      setDishes([]);
      setAlternatives([]);
      setRows([]);
      say(
        "I cannot verify that exclusion. Could you clarify your restrictions?",
      );
      return;
    }
    criteria.current = pref;
    if (q.budget) budget.current = q.budget;
    if (q.action === "preview") {
      await inspect(c);
      return;
    }
    if (q.action === "cart") {
      await sync();
      setDrawer(true);
      return;
    }
    if (q.action === "track" || q.action === "cancel") {
      if (!order) {
        say("Which order? Enter its order ID to track it.");
        return;
      }
      if (q.action === "cancel") {
        say("Use Cancel order on the order card to confirm.");
        return;
      }
      setOrder(await tool<Order>("track_order", { order_id: order.order_id }));
      return;
    }
    if (q.action === "swap") {
      if (!c?.restaurant_id) {
        say("Which restaurant should I look at?");
        return;
      }
      const m = await tool<Menu>("get_menu", {
        restaurant_id: c.restaurant_id,
      });
      setMenu(m);
      setRows([]);
      setDishes(
        m.dishes.filter(
          (d) =>
            permitted(d, criteria.current) &&
            d.price <= remaining(c, budget.current) &&
            d.spice_level <=
              Math.max(...c.items.map((i) => i.dish.spice_level)) - 1,
        ),
      );
      say(
        "Here are milder choices. Add the one you want and remove the original in your cart. I won't swap without your choice.",
      );
      return;
    }
    if (q.action === "set" || q.action === "remove") {
      const items = c?.items.map((i) => i.dish) || [];
      let hit = matches(items, q.clean);
      if (
        !hit.length &&
        /^(make (it|that) \d+|remove (it|that))$/.test(q.clean)
      )
        hit = items.filter((i) => i.id === last.current || items.length === 1);
      if (
        hit.length !== 1 ||
        q.ambiguous ||
        /increase|decrease/.test(q.clean) ||
        (q.action === "set" && !q.quantity) ||
        q.budget
      ) {
        say(
          "Which item and final quantity? Use the quantity controls in your cart.",
        );
        return;
      }
      await edit(hit[0], q.action, q.quantity, c);
      return;
    }
    if (q.budget && q.filters.max_price! < 0) {
      say("Please choose a positive upper limit.");
      budget.current = undefined;
      return;
    }

    const found = rows.find((r) =>
      [r.id, r.name].some((x) => x.toLowerCase() === text.toLowerCase()),
    );
    if (found) {
      await choose(found.id, c);
      return;
    }

    const query = dishQuery(pref.clean);
    const qty = named
      ? (intent(text.split(/\bfrom\b/i)[0]).quantity ?? 1)
      : (q.quantity ?? 1);
    const cap = remaining(c, budget.current);
    setAlternatives([]);
    if (qty <= 0 || cap <= 0) {
      setRows([]);
      setDishes([]);
      say("Please check your quantity and remaining budget.");
      return;
    }
    if (menu && !named && q.action === "add") {
      const hit = matches(dishes, pref.clean).filter(
        (d) =>
          qualifies(d, query) &&
          permitted(d, pref) &&
          permitted(d, criteria.current),
      );
      if (
        hit.length === 1 &&
        !q.ambiguous &&
        q.quantity &&
        !pref.spice &&
        !q.filters.max_eta_minutes &&
        (!q.filters.cuisine || q.filters.cuisine === menu.restaurant.cuisine)
      ) {
        await edit(hit[0], "add", q.quantity, c);
        return;
      }
    }
    requestedQty.current = qty;
    selection.current.clear();
    setMenu(undefined);
    setDishes([]);
    setRows([]);
    const filters = {
      ...q.filters,
      vegetarian: pref.veg,
      max_price: Number.isFinite(cap) ? Math.floor(cap / qty) : undefined,
    };
    const search = async (args: Partial<typeof filters>) =>
      (await tool<{ restaurants: Restaurant[] }>("search_restaurants", args))
        .restaurants;
    const results = await search(named ? {} : filters);
    const candidates = named
      ? results.filter((r) => r.name.toLowerCase() === named.toLowerCase())
      : results;
    if (named && !candidates.length) {
      say(
        named + " was not found among eligible open restaurants in your city.",
      );
      return;
    }
    if (
      !named &&
      !query &&
      !pref.spice &&
      !q.budget &&
      !filters.cuisine &&
      !filters.max_eta_minutes &&
      !pref.jain &&
      !q.filters.vegetarian &&
      pref.excluded.length === (active?.allergens.length ?? 0) &&
      qty === 1
    ) {
      setRows(rank(candidates, q.clean));
      say(
        candidates.length
          ? "Which restaurant would you like?"
          : "No matching open restaurants.",
      );
      return;
    }
    const exact: Restaurant[] = [],
      other: Restaurant[] = [];
    let suggestion = "";
    const scan = async (places: Restaurant[], alternative = false) => {
      for await (const { r, items } of discover(
        rank(places, query || pref.clean),
        "",
        (id) => tool<Menu>("get_menu", { restaurant_id: id }),
        (m, r) => shortlist(m, r, pref, cap, qty, filters.max_eta_minutes),
      )) {
        const hits = items.filter((d) => qualifies(d, query));
        const direct =
          hits.length && (!alternative || filters.cuisine === "Biryani");
        const options = direct ? hits : items;
        selection.current.set(r.id, new Set(options.map((d) => d.id)));
        if (!direct && !suggestion)
          suggestion =
            options[0].name +
            " at " +
            r.name +
            " (₹" +
            options[0].price * qty +
            " for " +
            qty +
            ")";
        const list = direct ? exact : other;
        list.push({ ...r, min_price: options[0].price });
      }
    };
    await scan(candidates);
    if (!named && !exact.length && filters.cuisine) {
      const more = await search({ ...filters, cuisine: undefined });
      await scan(
        more.filter((r) => !results.some((x) => x.id === r.id)),
        true,
      );
    }
    if (exact.length) {
      if (named && exact.length === 1) {
        await choose(exact[0].id, c);
        return;
      }
      setRows(exact);
      say(
        "Which restaurant should I open? I checked eligible dishes for " +
          qty +
          ".",
      );
    } else {
      setAlternatives(other);
      say(
        (query || filters.cuisine || "That selection") +
          " is unavailable within your restrictions and budget. " +
          (pref.excluded.length
            ? "Excluding " + pref.excluded.join(", ") + ". "
            : "") +
          (other.length
            ? "Alternative: " +
              suggestion +
              ". Would you like to review other options?"
            : "I found no verified alternative."),
      );
    }
  }
  const count = cart?.items.reduce((a, x) => a + x.quantity, 0) || 0;
  return (
    <>
      <header>
        <strong>
          <span className="logo">
            <Leaf size={21} />
          </span>
          Twiggy <em>Genie</em>
        </strong>
        <button
          className="location"
          onClick={() => setMode(profile && !guest ? "address" : "guest")}
          disabled={guest}
        >
          <MapPin size={16} />
          {profile?.city || "Choose city"}
        </button>
        <button className="mobile" onClick={() => setDrawer(true)}>
          <ShoppingBag size={18} />
          {count}
        </button>
        {profile ? (
          <button
            disabled={!!busy}
            onClick={() =>
              run(async () => {
                await api("logout");
                sessionStorage.removeItem("guest");
                location.reload();
              })
            }
          >
            {guest ? "Exit demo" : "Sign out"}
          </button>
        ) : (
          <button onClick={() => setMode("login")}>
            <UserRound size={17} />
            Sign in
          </button>
        )}
      </header>
      <main>
        <section className="conversation">
          <div className="bar">
            <span>
              <i /> Genie assistant
            </span>
            <button onClick={() => setShowTrace(!showTrace)}>
              <Terminal size={16} />
              Tool calls · {traces.length}
            </button>
          </div>
          {showTrace && (
            <div className="traces">
              <button onClick={() => setShowTrace(false)}>
                Close trace <X size={14} />
              </button>
              {!traces.length && <p>No calls yet.</p>}
              {traces.map((t, i) => (
                <div key={i}>
                  <b>{t.name}</b> · {t.status}
                  <code>{t.args}</code>
                  {t.result}
                </div>
              ))}
            </div>
          )}
          <div className="log" ref={log} aria-live="polite">
            {!messages.length && !order ? (
              <div className="welcome">
                <Genie />
                <h1>
                  What are you <em>craving?</em>
                </h1>
                <p>Tell me a cuisine, a budget, or a dish you love.</p>
                <div className="prompts">
                  {prompts.map(([q, Icon]) => (
                    <button
                      key={q}
                      disabled={!!busy}
                      onClick={() => run(() => chat(q))}
                    >
                      <Icon size={21} />
                      {q}
                      <ArrowUpRight size={15} />
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((m, i) => (
                <div className={m.user ? "bubble user" : "bubble"} key={i}>
                  {m.text}
                </div>
              ))
            )}
            {alternatives.length > 0 && (
              <button
                disabled={!!busy}
                onClick={() => {
                  setRows(alternatives);
                  setAlternatives([]);
                  say(
                    "Alternative dishes only. Choose a restaurant to review them.",
                  );
                }}
              >
                Show alternatives
              </button>
            )}
            {rows.map((r) => (
              <button
                className="row"
                key={r.id}
                disabled={!!busy}
                onClick={() => run(() => choose(r.id))}
              >
                <span>
                  <b>{r.name}</b>
                  <small>
                    {r.cuisine} · from ₹{r.min_price} · {r.id}
                  </small>
                </span>
                <Star size={14} />
                {r.rating}
                {r.eta_minutes && <small>{r.eta_minutes} min</small>}
                <ChevronRight size={18} />
              </button>
            ))}
            {dishes.length > 0 && (
              <button
                disabled={!!busy}
                onClick={() => run(() => chat("Help me choose"))}
              >
                Help me choose <ArrowUpRight size={15} />
              </button>
            )}
            {dishes.map((d) => (
              <div className="row" key={d.id}>
                <span>
                  <b>{d.name}</b>
                  <small>
                    {d.id} · {d.veg_type} · Spice {d.spice_level}/5 ·{" "}
                    {d.allergens?.join(", ") ||
                      (d.allergens === null
                        ? "Unverified allergens"
                        : "No listed allergens")}
                  </small>
                  {d.blocked_reason && (
                    <small className="bad">{d.blocked_reason}</small>
                  )}
                </span>
                ₹{d.price}
                <button
                  disabled={!!busy || !!d.blocked_reason}
                  aria-label={"Add " + d.name}
                  onClick={() => run(() => edit(d, "add"))}
                >
                  <Plus size={17} />
                </button>
              </div>
            ))}
            {preview && (
              <article>
                <h3>Order preview · {shop}</h3>
                {preview.cart.items.map((l) => (
                  <p key={l.dish.id}>
                    {l.quantity} × {l.dish.name} · ₹{l.subtotal}
                  </p>
                ))}
                <b>Total ₹{preview.cart.total}</b>
                <small>
                  Budget {preview.cart.effective_budget ?? "unset"} ·{" "}
                  {profile?.diet} · Avoid{" "}
                  {profile?.allergens.join(", ") || "none listed"}
                </small>
                <p>
                  {preview.destination.address_text || "Simulated destination"},{" "}
                  {preview.destination.city} · {preview.eta_minutes} min
                </p>
                <small>
                  Expires {new Date(preview.expires_at).toLocaleTimeString()} ·{" "}
                  {preview.requires_second_confirmation
                    ? "Two passkey approvals"
                    : "One passkey approval"}
                </small>
                {guest ? (
                  <p>
                    Demo profiles can preview only. Sign in with a regular
                    account to place orders.
                  </p>
                ) : (
                  <>
                    <a
                      className="primary"
                      href={preview.review_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      onClick={() => setHandoff(true)}
                    >
                      Confirm & open secure review <ArrowUpRight size={17} />
                    </a>
                    {handoff && (
                      <button
                        disabled={!!busy}
                        onClick={() =>
                          run(async () => {
                            const o = await tool<Order>("place_order", {
                              review_url: preview.review_url,
                            });
                            setOrder(o);
                            setPreview(undefined);
                            setMenu(undefined);
                            setDishes([]);
                            say("Order placed.");
                            await sync();
                          })
                        }
                      >
                        Place after passkey approval
                      </button>
                    )}
                  </>
                )}
              </article>
            )}
            {order && (
              <article>
                <b>
                  {order.status.replaceAll("_", " ")} · {order.eta_minutes} min
                  ETA
                </b>
                <small>{order.order_id}</small>
                {["track_order", "cancel_order"].map((name) => (
                  <button
                    disabled={!!busy}
                    key={name}
                    onClick={() =>
                      run(async () =>
                        setOrder(
                          await tool<Order>(name, { order_id: order.order_id }),
                        ),
                      )
                    }
                  >
                    {name === "track_order" ? "Refresh status" : "Cancel order"}
                  </button>
                ))}
              </article>
            )}
          </div>
          <footer>
            {busy && (
              <small>
                <LoaderCircle className="spin" size={16} /> {waiting}…
              </small>
            )}
            {error && !mode && (
              <p role="alert" className="bad">
                {error}
              </p>
            )}
            <form
              className="compose"
              onSubmit={(e) => {
                e.preventDefault();
                if (input.trim()) run(() => chat(input.trim()));
              }}
            >
              <input
                value={input}
                disabled={!!busy}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask Genie for food…"
                aria-label="Message Genie"
              />
              <button
                className="primary"
                disabled={!!busy || !input.trim()}
                aria-label="Send"
              >
                <ArrowUp size={21} />
              </button>
            </form>
            <small className="note">
              Genie uses live menus · You approve every order
            </small>
          </footer>
        </section>
        <aside className={drawer ? "open" : ""}>
          <div className="bar">
            <h2>
              <ShoppingBag size={21} />
              Your cart <small>{count}</small>
            </h2>
            <button className="mobile" onClick={() => setDrawer(false)}>
              <X />
            </button>
          </div>
          {profile && (
            <div className="prefs">
              <Leaf size={16} />
              {profile.diet} ·{" "}
              {profile.allergens.length
                ? "Avoid " + profile.allergens.join(", ")
                : "No listed allergies"}
              <small>
                Budget{" "}
                {cart?.effective_budget != null
                  ? "₹" + cart.effective_budget
                  : "unset"}
              </small>
            </div>
          )}
          {!count ? (
            <div className="empty">
              <ShoppingBag size={46} strokeWidth={1.4} />
              <h3>Your bag is empty</h3>
              <p>
                Pick something delicious in chat
                <br />
                and it’ll appear here.
              </p>
            </div>
          ) : (
            <div className="items">
              <h3>{shop}</h3>
              {cart?.items.map(({ dish, quantity, subtotal }) => (
                <div key={dish.id}>
                  <b>{dish.name}</b>
                  <small>₹{dish.price} each</small>
                  <div className="actions">
                    <button
                      disabled={!!busy}
                      onClick={() =>
                        run(() =>
                          edit(
                            dish,
                            quantity === 1 ? "remove" : "set",
                            quantity - 1,
                          ),
                        )
                      }
                      aria-label="Decrease"
                    >
                      <Minus size={15} />
                    </button>
                    {quantity}
                    <button
                      disabled={!!busy}
                      onClick={() => run(() => edit(dish, "set", quantity + 1))}
                      aria-label="Increase"
                    >
                      <Plus size={15} />
                    </button>
                    <button
                      disabled={!!busy}
                      aria-label="Remove"
                      onClick={() => run(() => edit(dish, "remove"))}
                    >
                      <Trash2 size={15} />
                    </button>
                    <b>₹{subtotal}</b>
                  </div>
                </div>
              ))}
            </div>
          )}
          <div className="total">
            {drawer && error && <p className="bad">{error}</p>}
            <h3>
              Subtotal <span>₹{cart?.total || 0}</span>
            </h3>
            {cart?.blocked_reason && (
              <p className="bad">{cart.blocked_reason}</p>
            )}
            <button
              className="primary"
              disabled={!count || !!busy}
              onClick={() => run(() => inspect())}
            >
              Preview order <ChevronRight size={18} />
            </button>
            <small className="note">
              <ShieldCheck size={14} /> Secure passkey checkout
            </small>
          </div>
        </aside>
      </main>
      {mode && (
        <div className="shade">
          <form className="modal" onSubmit={auth}>
            <button
              type="button"
              className="close"
              onClick={() => {
                setMode(undefined);
                pending.current = "";
              }}
            >
              <X />
            </button>
            <h2>
              {
                {
                  login: "Welcome back",
                  guest: "Try Genie",
                  signup: "Create account",
                  address: "Delivery address",
                }[mode]
              }
            </h2>
            {mode === "guest" && (
              <p>
                Explore live menus with a temporary profile. For checkout, use a
                regular account.
              </p>
            )}
            {(mode === "login" || mode === "signup") && (
              <>
                <label>
                  Email
                  <input type="email" name="email" required />
                </label>
                <label>
                  Password
                  <input
                    name="password"
                    type="password"
                    minLength={12}
                    placeholder="12 characters minimum"
                    required
                  />
                </label>
              </>
            )}
            {(mode === "guest" || mode === "signup") && (
              <>
                <label>
                  Delivery city
                  <select name="city">
                    {[
                      "Bengaluru",
                      "Chennai",
                      "Delhi",
                      "Hyderabad",
                      "Mumbai",
                      "Pune",
                    ].map((x) => (
                      <option key={x}>{x}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Diet
                  <select name="diet">
                    {["veg", "nonveg", "jain", "eggetarian"].map((x) => (
                      <option key={x}>{x}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Default budget (₹)
                  <input
                    name="budget"
                    type="number"
                    min={0}
                    defaultValue={500}
                    required
                  />
                </label>
                Allergens
                <div className="checks">
                  {[
                    "dairy",
                    "gluten",
                    "soy",
                    "peanut",
                    "tree_nut",
                    "egg",
                    "shellfish",
                  ].map((x) => (
                    <label key={x}>
                      <input type="checkbox" name="allergen" value={x} />
                      {x}
                    </label>
                  ))}
                </div>
              </>
            )}
            {mode === "address" && (
              <>
                <label>
                  Address in {profile?.city}
                  <input name="address" required />
                </label>
                <label>
                  Latitude
                  <input type="number" name="lat" step="any" required />
                </label>
                <label>
                  Longitude
                  <input type="number" name="lng" step="any" required />
                </label>
              </>
            )}
            {error && <p className="bad">{error}</p>}
            <button className="primary" disabled={!!busy}>
              {waiting || "Continue"}
            </button>
            {mode !== "address" && (
              <button
                type="button"
                onClick={() => setMode(mode === "login" ? "signup" : "login")}
              >
                {mode === "login" ? "Create account" : "Sign in instead"}
              </button>
            )}
          </form>
        </div>
      )}
    </>
  );
}
