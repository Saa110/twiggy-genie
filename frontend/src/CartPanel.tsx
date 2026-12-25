import type { ReactNode } from "react";
import type { Cart } from "./api";

export function VegMark({ type }: { type: string }) {
  const label = type === "veg" ? "Vegetarian" : type === "egg" ? "Contains egg" : "Non-vegetarian";
  return <span className={`mark ${type}`} role="img" aria-label={label} title={label} />;
}

export function Totals({ cart }: { cart: Cart }) {
  return (
    <dl className="totals">
      <dt>Dishes</dt>
      <dd>₹{cart.subtotal}</dd>
      <dt>Delivery</dt>
      <dd>{cart.delivery_fee ? `₹${cart.delivery_fee}` : "Free"}</dd>
      <dt className="sum">Total</dt>
      <dd className="sum">₹{cart.total}</dd>
    </dl>
  );
}

export function CartPanel(props: {
  cart: Cart | null;
  budget: ReactNode;
  disabled: boolean;
  onQuantity: (dishId: string, quantity: number) => void;
  onClear: () => void;
  onOrder: () => void;
}) {
  const { cart, disabled } = props;
  if (!cart?.items.length)
    return (
      <aside className="cart" aria-label="Cart">
        <h2>Cart</h2>
        <p className="quiet">Nothing here yet. Delivery is free when dishes come to more than ₹250.</p>
        {props.budget}
      </aside>
    );
  const limits = [...cart.avoid_allergens.map((a) => `no ${a.replace("_", " ")}`), ...(cart.veg_only ? ["veg only"] : [])];
  return (
    <aside className="cart" aria-label="Cart">
      <h2>{cart.restaurant_name}</h2>
      <p className="quiet">Arrives in about {cart.eta_minutes} minutes</p>
      <ul className="lines">
        {cart.items.map((i) => (
          <li key={i.dish_id}>
            <VegMark type={i.veg_type} />
            <span className="dish">
              {i.name}
              <small>₹{i.price} each</small>
            </span>
            <span className="stepper">
              <button aria-label={`One less ${i.name}`} disabled={disabled} onClick={() => props.onQuantity(i.dish_id, i.quantity - 1)}>
                −
              </button>
              <output>{i.quantity}</output>
              <button aria-label={`One more ${i.name}`} disabled={disabled || i.quantity >= 50} onClick={() => props.onQuantity(i.dish_id, i.quantity + 1)}>
                +
              </button>
            </span>
          </li>
        ))}
      </ul>
      {limits.length > 0 && <p className="quiet">For this cart: {limits.join(", ")}</p>}
      <Totals cart={cart} />
      {props.budget}
      {cart.warnings.map((w) => (
        <p key={w} className="warning">{w}</p>
      ))}
      <button className="primary" disabled={disabled} onClick={props.onOrder}>
        Review order
      </button>
      <button className="link" disabled={disabled} onClick={props.onClear}>
        Clear cart
      </button>
    </aside>
  );
}
