import { NextRequest, NextResponse } from "next/server";
import { backend } from "./backend";
import { tools } from "../agent";
const api = process.env.TWIGGY_API || "http://127.0.0.1:8000";
const origin = process.env.TWIGGY_WEB_ORIGIN || "http://localhost:3000";
const review = process.env.TWIGGY_REVIEW_ORIGIN || "https://localhost:8000";
const cookie = {
  httpOnly: true,
  sameSite: "strict" as const,
  secure: origin.startsWith("https:"),
  path: "/api",
};
function send(data: unknown, status = 200) {
  return NextResponse.json(data, {
    status,
    headers: { "Cache-Control": "no-store" },
  });
}
export async function POST(req: NextRequest) {
  if (
    req.headers.get("origin") !== origin ||
    req.headers.get("content-type") !== "application/json"
  )
    return send({ error: "Untrusted request" }, 403);
  try {
    const { action, args = {} } = await req.json();
    const token = req.cookies.get("tg")?.value;
    const login = ["login", "signup", "guest"].includes(action);
    if (!login && !token) return send({ error: "Sign in to continue" }, 401);
    const paths = new Map([
      ["login", "auth/login"],
      ["signup", "auth/signup"],
      ["guest", "eval/token"],
      ["logout", "auth/logout"],
      ["profile", "profile"],
      ["address", "addresses"],
    ]);
    const path = paths.get(action);
    if (!path && !tools.includes(action))
      return send({ error: "Unknown action" }, 400);
    const [reference, secret] = (
      req.cookies.get("confirmation")?.value || ""
    ).split(".");
    if (
      action === "place_order" &&
      (!reference ||
        args.review_url !== review + "/review?review_id=" + reference)
    )
      return send({ error: "Preview changed. Review your cart again." }, 409);
    const params =
      action === "place_order" ? { confirmation_id: secret } : args;
    if (action === "place_order" && !params.confirmation_id)
      return send({ error: "Preview again before placing." }, 409);
    const res = await backend(action, api + (path ? "/api/" + path : "/mcp"), {
      method: action === "profile" ? "GET" : "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json, text/event-stream",
        ...(!login ? { Authorization: "Bearer " + token } : {}),
      },
      body:
        action === "profile"
          ? undefined
          : JSON.stringify(
              path
                ? args
                : {
                    jsonrpc: "2.0",
                    id: 1,
                    method: "tools/call",
                    params: { name: action, arguments: params },
                  },
            ),
      redirect: "error",
      cache: "no-store",
    });
    if (action === "logout") {
      const out = send({});
      out.cookies.delete({ name: "tg", path: "/api" });
      out.cookies.delete({ name: "confirmation", path: "/api" });
      return out;
    }
    if (!res.ok)
      return send(
        {
          error:
            res.status === 401
              ? "Sign in again or check your credentials."
              : res.status === 422
                ? "Check your details, including city and password."
                : "Request rejected. Check your account and try again.",
        },
        res.status,
      );
    const data = await res.json();
    if (login) {
      const out = send({});
      out.cookies.set("tg", data.token, cookie);
      out.cookies.delete({ name: "confirmation", path: "/api" });
      return out;
    }
    if (path) return send(data);
    const result = data.result;
    if (!result || result.isError || !result.structuredContent) {
      const msg = result?.content?.[0]?.text;
      return send(
        {
          error:
            typeof msg === "string" && /^[a-zA-Z ,._-]{1,100}$/.test(msg)
              ? msg
              : "Tool request failed. Check the details and retry.",
        },
        409,
      );
    }
    const value = result.structuredContent;
    if (action === "preview_order") {
      const { confirmation_id, review_url, review_id, ...safe } = value;
      if (
        !confirmation_id ||
        review_url !== review + "/review?review_id=" + review_id ||
        !review.startsWith("https://")
      )
        return send({ error: "Check the independent review origin." }, 409);
      const out = send({ ...safe, review_url });
      out.cookies.set("confirmation", review_id + "." + confirmation_id, {
        ...cookie,
        maxAge: 300,
      });
      return out;
    }
    const out = send(value);
    if (["place_order", "add_to_cart"].includes(action))
      out.cookies.delete({ name: "confirmation", path: "/api" });
    return out;
  } catch {
    return send(
      {
        error:
          "Cannot reach Twiggy. Refresh the cart or check order history before retrying.",
      },
      502,
    );
  }
}
