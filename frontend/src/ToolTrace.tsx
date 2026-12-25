export type ToolStep = {
  id: string;
  name: string;
  input: Record<string, unknown>;
  ok?: boolean;
  data?: any;
};

const DOING: Record<string, string> = {
  search_restaurants: "Searched restaurants",
  get_menu: "Read the menu",
  add_to_cart: "Added to cart",
  update_cart_item: "Updated the cart",
  view_cart: "Checked the cart",
  preview_order: "Prepared a preview",
  place_order: "Placed the order",
  track_order: "Checked the order",
  cancel_order: "Cancelled the order",
};

function outcome({ ok, data, name }: ToolStep): string {
  if (ok === undefined) return "working…";
  if (!ok) return data?.error?.message ?? data?.message ?? "Failed";
  if (name === "search_restaurants")
    return data.total_restaurants
      ? `${data.total_restaurants} restaurants with safe matches`
      : (data.notes[0] ?? "No matches");
  if (name === "get_menu")
    return `${data.restaurant.name}: ${data.dishes.filter((d: any) => d.allowed).length} of ${data.dishes.length} dishes fit you`;
  const cart = data.cart ?? data;
  if (cart.items && cart.total !== undefined && !data.order_id)
    return cart.items.length ? `${cart.restaurant_name}, total ₹${cart.total}` : "Cart is empty";
  if (data.order_id) return `${data.order_id}: ${data.status.replaceAll("_", " ").toLowerCase()}`;
  return "Done";
}

export function ToolTrace({ steps }: { steps: ToolStep[] }) {
  return (
    <ul className="trace" aria-label="What Genie did">
      {steps.map((s) => (
        <li key={s.id} className={s.ok === undefined ? "busy" : s.ok ? "ok" : "failed"}>
          <details>
            <summary>
              <b>{s.ok === false ? `Blocked: ${s.name}` : (DOING[s.name] ?? s.name)}</b> {outcome(s)}
            </summary>
            <pre>
              {s.name}({JSON.stringify(s.input, null, 2)})
              {s.data && `\n\n→ ${JSON.stringify(s.data, null, 2)}`}
            </pre>
          </details>
        </li>
      ))}
    </ul>
  );
}
