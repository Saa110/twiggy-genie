import { useEffect, useState, type FormEvent } from "react";
import { api, type Account, type Token } from "./api";
import { ProfileFields } from "./ProfileFields";

export function Settings(props: { account: Account; onSaved: (account: Account) => void }) {
  const [profile, setProfile] = useState(props.account);
  const [tokens, setTokens] = useState<Token[]>([]);
  const [created, setCreated] = useState<Token | null>(null);
  const [message, setMessage] = useState("");
  const [copied, setCopied] = useState(false);
  const endpoint = `${location.origin}/mcp`;

  const fail = (e: Error) => setMessage(e.message);
  const loadTokens = () => api<Token[]>("/tokens").then(setTokens).catch(fail);
  useEffect(() => void loadTokens(), []);

  async function save(e: FormEvent) {
    e.preventDefault();
    const { diet, city, allergens, budget, address } = profile;
    try {
      const saved = await api<Account>("/profile", "PATCH", { diet, city, allergens, budget, address });
      setProfile(saved);
      props.onSaved(saved);
      setMessage("Saved.");
    } catch (err) {
      fail(err as Error);
    }
  }

  async function create() {
    try {
      setCreated(await api<Token>("/tokens", "POST", { label: `Created ${new Date().toLocaleDateString()}` }));
      setCopied(false);
      loadTokens();
    } catch (err) {
      fail(err as Error);
    }
  }

  return (
    <div className="settings">
      <form className="card" onSubmit={save}>
        <h2>Your profile</h2>
        <ProfileFields value={profile} onChange={(v) => { setProfile({ ...profile, ...v }); setMessage(""); }} />
        <button className="primary">Save profile</button>
        <p role="status">{message}</p>
      </form>
      <section className="card">
        <h2>Order from another assistant</h2>
        <p>
          Connect Cursor, Claude or any MCP client to <code>{endpoint}</code> with a token as the
          bearer token. A token can place orders as you, so keep it private.
        </p>
        {created?.token && (
          <div className="secret">
            <code>{created.token}</code>
            <button
              onClick={() => navigator.clipboard.writeText(created.token!).then(() => setCopied(true))}
            >
              {copied ? "Copied" : "Copy"}
            </button>
            <small>Copy it now. It will not be shown again.</small>
          </div>
        )}
        <button onClick={create}>Create a token</button>
        <ul className="tokens">
          {tokens.map((t) => (
            <li key={t.id}>
              <span>
                {t.label}
                <small>Expires {new Date(t.expires_at).toLocaleDateString()}</small>
              </span>
              <button
                onClick={() => {
                  if (created?.id === t.id) setCreated(null);
                  api(`/tokens/${t.id}`, "DELETE").then(loadTokens).catch(fail);
                }}
              >
                Revoke
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
