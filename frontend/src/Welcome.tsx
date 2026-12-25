import { useState, type FormEvent } from "react";
import { api, type Account } from "./api";
import { ProfileFields, type ProfileValues } from "./ProfileFields";

export function Welcome({ onLogin }: { onLogin: (account: Account) => void }) {
  const [joining, setJoining] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [profile, setProfile] = useState<ProfileValues>({
    diet: "veg",
    city: "Bengaluru",
    allergens: [],
    budget: null,
    address: "",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onLogin(
        joining
          ? await api<Account>("/auth/signup", "POST", { email, password, name, ...profile })
          : await api<Account>("/auth/login", "POST", { email, password }),
      );
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="welcome">
      <section className="pitch">
        <p className="brand">twiggy</p>
        <h1>Say what you feel like eating.</h1>
        <p>
          Genie finds it, keeps to your diet and allergies, and orders only after you say yes.
        </p>
      </section>
      <form className="card" onSubmit={submit}>
        <h2>{joining ? "Create your account" : "Log in"}</h2>
        {joining && (
          <label>
            Name
            <input value={name} maxLength={80} autoComplete="name" onChange={(e) => setName(e.target.value)} />
          </label>
        )}
        <label>
          Email
          <input
            type="email"
            required
            value={email}
            autoComplete="email"
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <label>
          Password
          <input
            type="password"
            required
            minLength={joining ? 8 : 1}
            value={password}
            autoComplete={joining ? "new-password" : "current-password"}
            onChange={(e) => setPassword(e.target.value)}
          />
          {joining && <small>At least 8 characters.</small>}
        </label>
        {joining && <ProfileFields value={profile} onChange={setProfile} />}
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary" disabled={busy}>
          {joining ? "Create account" : "Log in"}
        </button>
        <button type="button" className="link" onClick={() => { setJoining(!joining); setError(""); }}>
          {joining ? "I already have an account" : "New here? Create an account"}
        </button>
      </form>
    </main>
  );
}
