import { useEffect, useRef, useState } from "react";
import { api, chat, type Account, type Cart, type Order, type Preview } from "./api";
import { Budget } from "./Budget";
import { CartPanel, Totals } from "./CartPanel";
import { OrderCard } from "./OrderCard";
import { ToolTrace, type ToolStep } from "./ToolTrace";
import { canListen, listen, speak, stopSpeaking } from "./voice";

type Message = {
  id: number;
  from: "user" | "genie";
  text: string;
  steps: ToolStep[];
  preview?: Preview;
  order?: Order;
  error?: string;
  footer?: string;
};

const CHANGES_CART = ["add_to_cart", "update_cart_item", "view_cart"];

/** Genie is told to avoid markdown; if **bold** slips through, show it as bold. */
const withBold = (text: string) =>
  text.split(/\*\*(.+?)\*\*/).map((part, i) => (i % 2 ? <b key={i}>{part}</b> : part));

/** False once the cart was edited in the side panel, when the old preview no longer counts. */
const sameCart = (a: Cart, b: Cart | null) =>
  JSON.stringify(a.items.map((i) => [i.dish_id, i.quantity])) ===
  JSON.stringify(b?.items.map((i) => [i.dish_id, i.quantity]));

export function Chat(props: { account: Account; onSaved: (account: Account) => void }) {
  const { account } = props;
  const [messages, setMessages] = useState<Message[]>([]);
  const [cart, setCart] = useState<Cart | null>(null);
  const [ideas, setIdeas] = useState<{ greeting: string; ideas: string[] } | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [listening, setListening] = useState(false);
  const conversation = useRef<string | null>(null);
  const nextId = useRef(1);
  const stopListening = useRef<(() => void) | null>(null);
  const end = useRef<HTMLDivElement>(null);

  const loadCart = () => api<Cart>("/cart").then(setCart).catch((e) => setNotice(e.message));

  useEffect(() => {
    loadCart();
    api<{ greeting: string; ideas: string[] }>("/suggestions").then(setIdeas).catch(() => {});
    return () => {
      stopListening.current?.();
      stopSpeaking();
    };
  }, [account]);

  // Braces matter: scrollIntoView can return a promise, which React would take for a cleanup.
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages]);

  async function send(text: string, spoken = false) {
    text = text.trim();
    if (!text || busy) return;
    stopSpeaking();
    setBusy(true);
    setNotice("");
    setDraft("");
    const id = nextId.current;
    nextId.current += 2;
    setMessages((all) => [
      ...all,
      { id, from: "user", text, steps: [] },
      { id: id + 1, from: "genie", text: "", steps: [] },
    ]);
    const update = (change: (m: Message) => Partial<Message>) =>
      setMessages((all) => all.map((m) => (m.id === id + 1 ? { ...m, ...change(m) } : m)));
    let reply = "";
    let afterTool = false;
    try {
      await chat(text, conversation.current, (e) => {
        if (e.type === "conversation") conversation.current = e.id;
        else if (e.type === "text") {
          const piece = afterTool && reply ? `\n${e.text}` : e.text;
          afterTool = false;
          reply += piece;
          update((m) => ({ text: m.text + piece }));
        } else if (e.type === "tool_start") {
          afterTool = true;
          update((m) => ({ steps: [...m.steps, { id: e.id, name: e.name, input: e.input }] }));
        } else if (e.type === "tool_result") {
          update((m) => ({
            steps: m.steps.map((s) => (s.id === e.id ? { ...s, ok: e.ok, data: e.data } : s)),
            ...(e.ok && CHANGES_CART.includes(e.name) ? { preview: undefined } : {}),
            ...(e.ok && e.name === "preview_order" ? { preview: e.data } : {}),
            ...(e.ok && e.data.order_id ? { order: e.data } : {}),
          }));
          if (e.ok && CHANGES_CART.includes(e.name)) setCart(e.data);
        } else if (e.type === "error") update(() => ({ error: e.message }));
        else if (e.type === "done" && e.tool_calls)
          update(() => ({ footer: `${e.tool_calls} tool ${e.tool_calls === 1 ? "call" : "calls"} in ${e.seconds} s` }));
      });
    } catch (e) {
      update(() => ({ error: (e as Error).message }));
    }
    if (spoken && reply) speak(reply);
    await loadCart();
    setBusy(false);
  }

  function toggleVoice() {
    if (listening) return stopListening.current?.();
    stopSpeaking();
    setNotice("");
    setListening(true);
    stopListening.current = listen(
      (text, final) => {
        setDraft(text);
        if (final) send(text, true);
      },
      (error) => {
        setListening(false);
        if (error) setNotice(error);
      },
    );
  }

  const change = (path: string, method: string, body?: unknown) =>
    api<Cart>(path, method, body)
      .then(setCart)
      .catch((e) => setNotice(e.message));

  return (
    <div className="workspace">
      <main className="chat">
        <div className="messages" aria-live="polite">
          {messages.length === 0 && (
            <section className="opening">
              <h1>
                {ideas?.greeting ?? "Hello"}
                {account.name && `, ${account.name.split(" ")[0]}`}. What would you like to eat?
              </h1>
              <div className="ideas">
                {ideas?.ideas.map((i) => (
                  <button key={i} onClick={() => send(i)}>
                    {i}
                  </button>
                ))}
              </div>
              <p className="quiet">English, Hindi or Hinglish all work.</p>
            </section>
          )}
          {messages.map((m, index) => {
            const last = index === messages.length - 1;
            return (
              <article key={m.id} className={m.from}>
                {m.steps.length > 0 && <ToolTrace steps={m.steps} />}
                {m.text && <p className="bubble">{withBold(m.text)}</p>}
                {m.from === "genie" && last && busy && !m.text && !m.steps.length && (
                  <p className="quiet">Thinking…</p>
                )}
                {m.preview && (
                  <div className="card preview">
                    <strong>{m.preview.cart.restaurant_name}</strong>
                    <ul>
                      {m.preview.cart.items.map((i) => (
                        <li key={i.dish_id}>
                          {i.quantity} × {i.name} <span>₹{i.line_total}</span>
                        </li>
                      ))}
                    </ul>
                    <Totals cart={m.preview.cart} />
                    <p className="quiet">
                      To {m.preview.address}, in about {m.preview.cart.eta_minutes} minutes
                    </p>
                    {m.preview.cart.warnings.map((w) => (
                      <p key={w} className="warning">{w}</p>
                    ))}
                    {last && !busy && sameCart(m.preview.cart, cart) && (
                      <button className="primary" onClick={() => send("Yes")}>
                        Yes, order for ₹{m.preview.cart.total}
                      </button>
                    )}
                  </div>
                )}
                {m.order && <OrderCard key={m.order.order_id} initial={m.order} />}
                {m.error && <p className="error" role="alert">{m.error}</p>}
                {m.footer && <small className="quiet">{m.footer}</small>}
              </article>
            );
          })}
          <div ref={end} />
        </div>
        {notice && <p className="error" role="alert">{notice}</p>}
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            send(draft);
          }}
        >
          {canListen && (
            <button
              type="button"
              className={listening ? "mic on" : "mic"}
              aria-pressed={listening}
              disabled={busy}
              onClick={toggleVoice}
            >
              {listening ? "Listening…" : "Speak"}
            </button>
          )}
          <input
            aria-label="Message to Genie"
            placeholder="Something spicy under ₹300, no peanuts"
            value={draft}
            maxLength={1000}
            onChange={(e) => setDraft(e.target.value)}
          />
          <button className="primary" disabled={busy || !draft.trim()}>
            Send
          </button>
        </form>
      </main>
      <CartPanel
        cart={cart}
        budget={
          <Budget
            budget={account.budget}
            disabled={busy}
            onSave={(budget) => api<Account>("/profile", "PATCH", { budget }).then(props.onSaved)}
          />
        }
        disabled={busy}
        onQuantity={(id, quantity) => change(`/cart/items/${id}`, "PUT", { quantity })}
        onClear={() => change("/cart", "DELETE")}
        onOrder={() => send("Show me the order preview")}
      />
    </div>
  );
}
