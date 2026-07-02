import React, { useEffect, useState } from "react";
import { useChatStore } from "../../store/chatStore";

export default function RoomList() {
  const { rooms, activeRoomId, setActiveRoom, fetchRooms, createRoom } = useChatStore();
  const [showCreate, setShowCreate] = useState(false);
  const [newRoomName, setNewRoomName] = useState("");

  useEffect(() => { fetchRooms(); }, [fetchRooms]);

  const handleCreate = async () => {
    if (!newRoomName.trim()) return;
    await createRoom(newRoomName.trim(), true);
    setNewRoomName("");
    setShowCreate(false);
  };

  return (
    <div style={styles.container}>
      <div style={styles.header}>
        <span style={styles.headerText}>GridChat</span>
        <button onClick={() => setShowCreate(!showCreate)} style={styles.newBtn}>+</button>
      </div>

      {showCreate && (
        <div style={styles.createForm}>
          <input
            value={newRoomName}
            onChange={(e) => setNewRoomName(e.target.value)}
            placeholder="Room name"
            style={styles.createInput}
            onKeyDown={(e) => e.key === "Enter" && handleCreate()}
            autoFocus
          />
          <button onClick={handleCreate} style={styles.createBtn}>Create</button>
        </div>
      )}

      <div style={styles.list}>
        {rooms.map((room) => (
          <div
            key={room.id}
            onClick={() => setActiveRoom(room.id)}
            style={{
              ...styles.roomItem,
              ...(activeRoomId === room.id ? styles.activeRoom : {}),
            }}
          >
            <div style={styles.roomIcon}>{room.is_group ? "👥" : "💬"}</div>
            <div style={styles.roomInfo}>
              <span style={styles.roomName}>{room.name}</span>
              <span style={styles.memberCount}>{room.member_count} members</span>
            </div>
            {room.unread_count > 0 && (
              <span style={styles.unreadBadge}>{room.unread_count > 99 ? "99+" : room.unread_count}</span>
            )}
          </div>
        ))}
        {rooms.length === 0 && (
          <div style={styles.empty}>No rooms yet. Create one above!</div>
        )}
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  container: {
    width: 260, background: "#1e293b", height: "100vh",
    display: "flex", flexDirection: "column", borderRight: "1px solid #334155",
  },
  header: {
    display: "flex", alignItems: "center", justifyContent: "space-between",
    padding: "16px 14px", borderBottom: "1px solid #334155",
  },
  headerText: { color: "#f8fafc", fontWeight: 700, fontSize: 16 },
  newBtn: {
    background: "#3b82f6", color: "#fff", border: "none",
    borderRadius: 6, width: 28, height: 28, cursor: "pointer",
    fontSize: 20, lineHeight: "28px", textAlign: "center",
  },
  createForm: { padding: "10px 14px", borderBottom: "1px solid #334155" },
  createInput: {
    width: "100%", background: "#0f172a", border: "1px solid #475569",
    borderRadius: 6, color: "#f8fafc", padding: "8px 10px",
    fontSize: 13, outline: "none", boxSizing: "border-box",
  },
  createBtn: {
    marginTop: 6, background: "#3b82f6", color: "#fff", border: "none",
    borderRadius: 6, padding: "6px 14px", cursor: "pointer", fontSize: 13,
  },
  list: { flex: 1, overflowY: "auto", padding: "8px 0" },
  roomItem: {
    display: "flex", alignItems: "center", gap: 10,
    padding: "10px 14px", cursor: "pointer", borderRadius: 6, margin: "2px 6px",
  },
  activeRoom: { background: "#3b82f620" },
  roomIcon: { fontSize: 18 },
  roomInfo: { display: "flex", flexDirection: "column", minWidth: 0 },
  roomName: {
    color: "#f8fafc", fontSize: 14, fontWeight: 500,
    overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
  },
  memberCount: { color: "#64748b", fontSize: 11 },
  empty: { color: "#475569", fontSize: 13, padding: "20px 14px", textAlign: "center" },
  unreadBadge: {
    background: "#3b82f6", color: "#fff", borderRadius: 10,
    fontSize: 10, fontWeight: 700, padding: "2px 6px", marginLeft: "auto", flexShrink: 0,
  },
};
