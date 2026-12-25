import { useEffect, useState } from "react";
import { api, ApiError, type Account } from "./api";
import { Chat } from "./Chat";
import { Settings } from "./Settings";
import { Welcome } from "./Welcome";

export function App() {
  const [account, setAccount] = useState<Account | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "offline">("loading");
  const [page, setPage] = useState<"chat" | "settings">("chat");
  const [chatNumber, setChatNumber] = useState(1);

  useEffect(() => {
    api<Account>("/profile")
      .then(setAccount)
      .then(() => setState("ready"))
      .catch((e) => setState(e instanceof ApiError && e.status === 401 ? "ready" : "offline"));
  }, []);

  if (state === "loading") return <p className="center quiet">Loading…</p>;
  if (state === "offline")
    return <p className="center">Twiggy can't be reached right now. Reload the page to try again.</p>;
  if (!account) return <Welcome onLogin={setAccount} />;

  return (
    <div className="app">
      <header>
        <span className="brand">twiggy</span>
        <nav>
          <button aria-current={page === "chat" ? "page" : undefined} onClick={() => setPage("chat")}>
            Genie
          </button>
          <button aria-current={page === "settings" ? "page" : undefined} onClick={() => setPage("settings")}>
            Profile and tokens
          </button>
          {page === "chat" && <button onClick={() => setChatNumber(chatNumber + 1)}>New chat</button>}
          <button
            onClick={() =>
              api("/auth/logout", "POST").finally(() => {
                setAccount(null);
                setPage("chat");
              })
            }
          >
            Log out
          </button>
        </nav>
      </header>
      {/* The chat stays mounted so a visit to settings does not lose it. */}
      <div className="page" hidden={page !== "chat"}>
        <Chat key={chatNumber} account={account} onSaved={setAccount} />
      </div>
      {page === "settings" && <Settings account={account} onSaved={setAccount} />}
    </div>
  );
}
