import React, { useEffect } from "react";
import { useChatStore } from "../../store/chatStore";
import { useAuthStore } from "../../store/authStore";

interface Props {
  roomId: number;
}

export default function MembersList({ roomId }: Props) {
  const members = useChatStore((s) => s.members[roomId] || []);
  const fetchMembers = useChatStore((s) => s.fetchMembers);
  const deleteRoom = useChatStore((s) => s.deleteRoom);
  const currentUser = useAuthStore((s) => s.user);

  const myRole = members.find((m) => m.id === currentUser?.id)?.role;
  const isAdmin = myRole === "admin";

  useEffect(() => {
    fetchMembers(roomId);
  }, [roomId, fetchMembers]);

  const handleDeleteRoom = async () => {
    if (!confirm("Delete this room? This cannot be undone.")) return;
    await deleteRoom(roomId);
  };

  return (
    <div style={styles.panel}>
      <div style={styles.header}>Members · {members.length}</div>
      <div style={styles.list}>
        {members.map((m) => (
          <div key={m.id} style={styles.item}>
            <div style={styles.avatar}>{m.username[0].toUpperCase()}</div>
            <div style={styles.info}>
              <span style={styles.name}>
                {m.username}
                {m.id === currentUser?.id && <span style={styles.you}> (you)</span>}
              </span>
              <span style={styles.status}>
                <span style={{ ...styles.dot, background: m.is_active ? "#22c55e" : "#475569" }} />
                {m.role === "admin" ? (
                  <span style={styles.adminBadge}>admin</span>
                ) : (
                  m.is_active ? "active" : "inactive"
                )}
              </span>
            </div>
          </div>
        ))}
      </div>
      {isAdmin && (
        <div style={styles.footer}>
          <button onClick={handleDeleteRoom} style={styles.deleteBtn}>
            🗑 Delete Group
          </button>
        </div>
      )}
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  panel: {
    width: 220,
    borderLeft: "1px solid #1e293b",
    background: "#1e293b",
    display: "flex",
    flexDirection: "column",
    height: "100%",
    flexShrink: 0,
  },
  header: {
    padding: "14px 16px",
    color: "#94a3b8",
    fontSize: 12,
    fontWeight: 600,
    textTransform: "uppercase",
    letterSpacing: "0.05em",
    borderBottom: "1px solid #334155",
  },
  list: {
    overflowY: "auto",
    flex: 1,
    padding: "8px 0",
  },
  item: {
    display: "flex",
    alignItems: "center",
    gap: 10,
    padding: "8px 14px",
  },
  avatar: {
    width: 32,
    height: 32,
    borderRadius: "50%",
    background: "#3b82f6",
    color: "#fff",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    fontSize: 13,
    fontWeight: 700,
    flexShrink: 0,
  },
  info: {
    display: "flex",
    flexDirection: "column",
    minWidth: 0,
  },
  name: {
    color: "#f1f5f9",
    fontSize: 13,
    fontWeight: 500,
    overflow: "hidden",
    textOverflow: "ellipsis",
    whiteSpace: "nowrap",
  },
  you: {
    color: "#64748b",
    fontWeight: 400,
  },
  status: {
    display: "flex",
    alignItems: "center",
    gap: 4,
    color: "#64748b",
    fontSize: 11,
  },
  dot: {
    width: 6,
    height: 6,
    borderRadius: "50%",
    display: "inline-block",
  },
  adminBadge: {
    background: "#854d0e", color: "#fef08a", borderRadius: 4,
    fontSize: 10, fontWeight: 700, padding: "1px 5px",
  },
  footer: {
    padding: "10px 14px", borderTop: "1px solid #334155",
  },
  deleteBtn: {
    width: "100%", background: "transparent", border: "1px solid #ef4444",
    color: "#ef4444", borderRadius: 6, padding: "7px", cursor: "pointer",
    fontSize: 12, fontWeight: 600,
  },
};
