import { useEffect, useState } from "react";
import { api, type Order } from "./api";

const LABELS: Record<string, string> = {
  PLACED: "Order placed",
  ACCEPTED: "Restaurant accepted",
  PREPARING: "Being prepared",
  OUT_FOR_DELIVERY: "Out for delivery",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

/** Live order status, pushed by the server. EventSource reconnects by itself if the stream drops. */
export function OrderCard({ initial }: { initial: Order }) {
  const [order, setOrder] = useState(initial);
  const [error, setError] = useState("");
  const finished = order.status === "DELIVERED" || order.status === "CANCELLED";

  useEffect(() => {
    if (finished) return;
    const source = new EventSource(`/api/orders/${initial.order_id}/events`);
    source.onmessage = (e) => setOrder(JSON.parse(e.data));
    return () => source.close();
  }, [initial.order_id, finished]);

  return (
    <div className="card order">
      <p className="order-head">
        <strong>{LABELS[order.status]}</strong>
        <span>{finished ? order.order_id : `${order.minutes_left} min left`}</span>
      </p>
      <p className="quiet">
        {order.restaurant_name}: {order.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}. ₹{order.total}
      </p>
      <ol className="steps">
        {order.timeline.map((s) => (
          <li key={s.status} className={s.reached ? "reached" : ""}>
            {LABELS[s.status]}
          </li>
        ))}
      </ol>
      {order.can_cancel && (
        <button
          onClick={() =>
            api<Order>(`/orders/${order.order_id}/cancel`, "POST")
              .then(setOrder)
              .catch((e) => setError(e.message))
          }
        >
          Cancel order
        </button>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  );
}
