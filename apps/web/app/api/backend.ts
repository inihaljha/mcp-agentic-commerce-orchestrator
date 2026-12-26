// Only pure reads are safe to repeat. Even tracking can reconcile an order.
const reads = new Set(["profile", "search_restaurants", "get_menu"]);

export function timeoutMs(value = process.env.TWIGGY_BACKEND_TIMEOUT_MS) {
  const ms = Number(value);
  if (value === undefined) return 15000;
  if (!Number.isInteger(ms) || ms < 1000 || ms > 120000)
    throw new Error("Invalid TWIGGY_BACKEND_TIMEOUT_MS");
  return ms;
}

export async function backend(
  action: string,
  url: string,
  init: RequestInit,
  request = fetch,
  timeout = timeoutMs(),
) {
  const retry = reads.has(action);
  // Both attempts share a single deadline.
  const signal = AbortSignal.timeout(timeout);
  const send = () => {
    signal.throwIfAborted();
    return request(url, { ...init, signal });
  };
  try {
    const response = await send();
    if (!retry || ![502, 503, 504].includes(response.status)) return response;
    await response.body?.cancel();
  } catch (error) {
    if (!retry || signal.aborted || !(error instanceof TypeError)) throw error;
  }
  await new Promise((resolve) => setTimeout(resolve, 500));
  return send();
}
