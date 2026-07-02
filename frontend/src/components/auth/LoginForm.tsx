import React, { useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { useAuthStore } from "../../store/authStore";

export default function LoginForm() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const { login, isLoading } = useAuthStore();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await login(email, password);
      navigate("/");
    } catch (err: any) {
      setError(err.response?.data?.detail || "Login failed. Check your credentials.");
    }
  };

  return (
    <div style={styles.container}>
      <div style={styles.card}>
        <h1 style={styles.title}>GridChat</h1>
        <p style={styles.subtitle}>Sign in to your account</p>

        {error && <div style={styles.error}>{error}</div>}

        <form onSubmit={handleSubmit} style={styles.form}>
          <label style={styles.label}>Email</label>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@company.com"
            required
            style={styles.input}
          />

          <label style={styles.label}>Password</label>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="••••••••"
            required
            style={styles.input}
          />

          <button type="submit" disabled={isLoading} style={styles.button}>
            {isLoading ? "Signing in..." : "Sign In"}
          </button>
        </form>

        <p style={styles.footer}>
          Don't have an account?{" "}
          <Link to="/register" style={styles.link}>Register here</Link>
        </p>
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  container: {
    display: "flex", alignItems: "center", justifyContent: "center",
    minHeight: "100vh", background: "#0f172a",
  },
  card: {
    background: "#1e293b", borderRadius: 12, padding: "40px 36px",
    width: 380, boxShadow: "0 20px 60px rgba(0,0,0,0.4)",
  },
  title: { color: "#f8fafc", fontSize: 28, fontWeight: 700, margin: "0 0 4px" },
  subtitle: { color: "#94a3b8", margin: "0 0 28px", fontSize: 14 },
  error: {
    background: "#7f1d1d", color: "#fca5a5", padding: "10px 14px",
    borderRadius: 6, marginBottom: 16, fontSize: 13,
  },
  form: { display: "flex", flexDirection: "column", gap: 8 },
  label: { color: "#cbd5e1", fontSize: 13, fontWeight: 500 },
  input: {
    background: "#0f172a", border: "1px solid #334155", borderRadius: 6,
    color: "#f8fafc", padding: "10px 12px", fontSize: 14, marginBottom: 8,
    outline: "none",
  },
  button: {
    background: "#3b82f6", color: "#fff", border: "none", borderRadius: 6,
    padding: "11px 0", fontSize: 15, fontWeight: 600, cursor: "pointer",
    marginTop: 8,
  },
  footer: { color: "#64748b", fontSize: 13, textAlign: "center", marginTop: 20 },
  link: { color: "#3b82f6", textDecoration: "none" },
};
