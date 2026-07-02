import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useChatStore } from "../store/chatStore";
import { useAuthStore } from "../store/authStore";
import RoomList from "../components/sidebar/RoomList";
import ChatWindow from "../components/chat/ChatWindow";
import ProfileModal from "../components/auth/ProfileModal";

export default function ChatPage() {
  const navigate = useNavigate();
  const { activeRoomId, rooms } = useChatStore();
  const { user, logout } = useAuthStore();
  const [showProfile, setShowProfile] = useState(false);

  const activeRoom = rooms.find((r) => r.id === activeRoomId);

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  return (
    <div style={styles.layout}>
      {showProfile && <ProfileModal onClose={() => setShowProfile(false)} />}

      {/* Sidebar */}
      <div style={styles.sidebar}>
        <RoomList />
        {/* User info + logout at bottom of sidebar */}
        <div style={styles.userBar}>
          <div
            style={{ ...styles.userInfo, cursor: "pointer" }}
            onClick={() => setShowProfile(true)}
            title="Edit profile"
          >
            <span style={styles.avatar}>{user?.username?.[0]?.toUpperCase()}</span>
            <span style={styles.username}>{user?.username}</span>
          </div>
          <button onClick={handleLogout} style={styles.logoutBtn}>Logout</button>
        </div>
      </div>

      {/* Main area */}
      <div style={styles.main}>
        {activeRoom ? (
          <ChatWindow roomId={activeRoom.id} roomName={activeRoom.name} />
        ) : (
          <div style={styles.empty}>
            <div style={styles.emptyIcon}>💬</div>
            <h2 style={styles.emptyTitle}>Welcome to GridChat</h2>
            <p style={styles.emptyText}>Select a room to start chatting</p>
          </div>
        )}
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  layout: { display: "flex", height: "100vh", background: "#0f172a" },
  sidebar: {
    display: "flex", flexDirection: "column",
    width: 260, borderRight: "1px solid #334155",
  },
  main: { flex: 1, overflow: "hidden" },
  userBar: {
    display: "flex", alignItems: "center", justifyContent: "space-between",
    padding: "12px 14px", borderTop: "1px solid #334155",
  },
  userInfo: { display: "flex", alignItems: "center", gap: 8 },
  avatar: {
    width: 32, height: 32, background: "#3b82f6", borderRadius: "50%",
    display: "flex", alignItems: "center", justifyContent: "center",
    color: "#fff", fontWeight: 700, fontSize: 14,
  },
  username: { color: "#cbd5e1", fontSize: 13, fontWeight: 500 },
  logoutBtn: {
    background: "transparent", color: "#ef4444", border: "1px solid #ef4444",
    borderRadius: 6, padding: "4px 10px", cursor: "pointer", fontSize: 12,
  },
  empty: {
    display: "flex", flexDirection: "column", alignItems: "center",
    justifyContent: "center", height: "100%", gap: 12,
  },
  emptyIcon: { fontSize: 56 },
  emptyTitle: { color: "#f8fafc", margin: 0, fontSize: 22 },
  emptyText: { color: "#94a3b8", margin: 0 },
};
