export type Account = {
  email: string | null;
  name: string;
  diet: string;
  allergens: string[];
  city: string;
  address: string;
  budget: number | null;
};

export type CartLine = {
  dish_id: string;
  name: string;
  price: number;
  quantity: number;
  line_total: number;
  veg_type: string;
};

export type Cart = {
  restaurant_name: string | null;
  items: CartLine[];
  subtotal: number;
  delivery_fee: number;
  total: number;
  eta_minutes: number | null;
  avoid_allergens: string[];
  veg_only: boolean;
  warnings: string[];
};

export type Preview = { cart: Cart; address: string; needs_second_confirmation: boolean };

export type Order = {
  order_id: string;
  status: string;
  restaurant_name: string;
  items: { dish_id: string; name: string; quantity: number }[];
  total: number;
  minutes_left: number;
  can_cancel: boolean;
  timeline: { status: string; at: string; reached: boolean }[];
};

export type Token = { id: string; label: string; expires_at: string; token: string | null };

export type ChatEvent =
  | { type: "conversation"; id: string }
  | { type: "text"; text: string }
  | { type: "tool_start"; id: string; name: string; input: Record<string, unknown> }
  | { type: "tool_result"; id: string; name: string; ok: boolean; data: any }
  | { type: "error"; code: string; message: string }
  | { type: "done"; tool_calls: number; cost_usd: number; seconds: number };

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function failure(response: Response): Promise<ApiError> {
  const body = await response.json().catch(() => null);
  const invalid = body?.detail?.[0];
  const message =
    body?.error?.message ??
    (invalid ? `${invalid.loc?.at(-1)}: ${invalid.msg}` : "Something went wrong. Try again.");
  return new ApiError(response.status, message);
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw await failure(response);
  return response.status === 204 ? (undefined as T) : response.json();
}

/** Send one message and call onEvent for each server-sent event as it arrives. */
export async function chat(
  message: string,
  conversationId: string | null,
  onEvent: (event: ChatEvent) => void,
) {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, conversation_id: conversationId }),
  });
  if (!response.ok || !response.body) throw await failure(response);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const events = buffer.split("\n\n");
    buffer = events.pop()!;
    for (const e of events) if (e.startsWith("data: ")) onEvent(JSON.parse(e.slice(6)));
  }
}
