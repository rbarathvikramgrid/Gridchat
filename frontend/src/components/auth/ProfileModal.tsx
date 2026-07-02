import React, { useState } from "react";
import api from "../../services/api";
import { useAuthStore } from "../../store/authStore";
import { User } from "../../types";

interface Props {
  onClose: () => void;
}

export default function ProfileModal({ onClose }: Props) {
  const { user, setUser } = useAuthStore();
  const [username, setUsername] = useState(user?.username ?? "");
  const [bio, setBio] = useState(user?.bio ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const handleSave = async () => {
    setSaving(true);
    setError("");
    try {
      const res = await api.patch<User>("/users/me", { username, bio });
      setUser(res.data);
      onClose();
    } catch (e: any) {
      setError(e.response?.data?.detail ?? "Failed to save");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div style={styles.overlay} onClick={onClose}>
      <div style={styles.modal} onClick={(e) => e.stopPropagation()}>
        <div style={styles.header}>
          <span style={styles.title}>Edit Profile</span>
          <button onClick={onClose} style={styles.closeBtn}>✕</button>
        </div>

        <div style={styles.avatarRow}>
          <div style={styles.avatar}>{username[0]?.toUpperCase()}</div>
          <span style={styles.email}>{user?.email}</span>
        </div>

        <div style={styles.field}>
          <label style={styles.label}>Username</label>
          <input
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            style={styles.input}
          />
        </div>

        <div style={styles.field}>
          <label style={styles.label}>Bio</label>
          <textarea
            value={bio}
            onChange={(e) => setBio(e.target.value)}
            style={{ ...styles.input, resize: "vertical", minHeight: 80 }}
            placeholder="Tell everyone a bit about yourself…"
            maxLength={300}
          />
          <span style={styles.charCount}>{bio.length}/300</span>
        </div>

        {error && <div style={styles.error}>{error}</div>}

        <div style={styles.actions}>
          <button onClick={onClose} style={styles.cancelBtn}>Cancel</button>
          <button onClick={handleSave} disabled={saving} style={styles.saveBtn}>
            {saving ? "Saving…" : "Save"}
          </button>
        </div>
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  overlay: {
    position: "fixed", inset: 0, background: "rgba(0,0,0,0.6)",
    display: "flex", alignItems: "center", justifyContent: "center", zIndex: 500,
  },
  modal: {
    background: "#1e293b", borderRadius: 12, padding: 24,
    width: 380, display: "flex", flexDirection: "column", gap: 16,
    border: "1px solid #334155",
  },
  header: { display: "flex", justifyContent: "space-between", alignItems: "center" },
  title: { color: "#f8fafc", fontWeight: 700, fontSize: 16 },
  closeBtn: {
    background: "transparent", border: "none", color: "#94a3b8",
    cursor: "pointer", fontSize: 16,
  },
  avatarRow: { display: "flex", alignItems: "center", gap: 12 },
  avatar: {
    width: 48, height: 48, borderRadius: "50%", background: "#3b82f6",
    color: "#fff", display: "flex", alignItems: "center", justifyContent: "center",
    fontSize: 20, fontWeight: 700,
  },
  email: { color: "#64748b", fontSize: 13 },
  field: { display: "flex", flexDirection: "column", gap: 6 },
  label: { color: "#94a3b8", fontSize: 12, fontWeight: 600, textTransform: "uppercase" as const, letterSpacing: "0.05em" },
  input: {
    background: "#0f172a", border: "1px solid #334155", borderRadius: 8,
    color: "#f8fafc", padding: "10px 12px", fontSize: 14, outline: "none",
    fontFamily: "inherit",
  },
  charCount: { color: "#475569", fontSize: 11, alignSelf: "flex-end" },
  error: { color: "#ef4444", fontSize: 13 },
  actions: { display: "flex", gap: 8, justifyContent: "flex-end" },
  cancelBtn: {
    background: "transparent", border: "1px solid #334155", color: "#94a3b8",
    borderRadius: 8, padding: "8px 16px", cursor: "pointer", fontSize: 14,
  },
  saveBtn: {
    background: "#3b82f6", border: "none", color: "#fff",
    borderRadius: 8, padding: "8px 16px", cursor: "pointer", fontSize: 14, fontWeight: 600,
  },
};
