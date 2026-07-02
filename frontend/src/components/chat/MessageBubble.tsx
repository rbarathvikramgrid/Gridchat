import React, { useState } from "react";
import { Message } from "../../types";
import api from "../../services/api";
import { useChatStore } from "../../store/chatStore";

interface Props {
  message: Message;
  isOwn: boolean;
}

export default function MessageBubble({ message, isOwn }: Props) {
  const [hovered, setHovered] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const removeMessageForMe = useChatStore((s) => s.removeMessageForMe);

  const time = new Date(message.created_at).toLocaleTimeString([], {
    hour: "2-digit", minute: "2-digit",
  });

  const handleDeleteForMe = async () => {
    await api.delete(`/messages/${message.id}/me`);
    setMenuOpen(false);
    removeMessageForMe(message.id, message.room_id);
  };

  const handleDeleteForEveryone = async () => {
    await api.delete(`/messages/${message.id}`);
    setMenuOpen(false);
  };

  if (message.is_deleted) {
    return (
      <div style={{ ...styles.row, justifyContent: isOwn ? "flex-end" : "flex-start" }}>
        <span style={styles.deleted}>This message was deleted</span>
      </div>
    );
  }

  return (
    <div
      style={{ ...styles.row, justifyContent: isOwn ? "flex-end" : "flex-start" }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => { setHovered(false); setMenuOpen(false); }}
    >
      {/* Delete menu button — shown on hover */}
      {hovered && !menuOpen && (
        <button
          onClick={() => setMenuOpen(true)}
          style={{ ...styles.menuBtn, order: isOwn ? 0 : 1 }}
          title="Message options"
        >
          ···
        </button>
      )}

      {/* Dropdown menu */}
      {menuOpen && (
        <div style={{ ...styles.dropdown, [isOwn ? "right" : "left"]: 0 }}>
          <button onClick={handleDeleteForMe} style={styles.dropdownItem}>
            Delete for me
          </button>
          {isOwn && (
            <button onClick={handleDeleteForEveryone} style={{ ...styles.dropdownItem, color: "#ef4444" }}>
              Delete for everyone
            </button>
          )}
        </div>
      )}

      <div style={{ ...styles.bubble, ...(isOwn ? styles.ownBubble : styles.otherBubble) }}>
        {!isOwn && (
          <span style={styles.sender}>{message.sender_username || "Unknown"}</span>
        )}
        <span style={styles.content}>{message.content}</span>
        <span style={styles.time}>{time}</span>
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  row: { display: "flex", marginBottom: 2, alignItems: "center", gap: 6, position: "relative" },
  bubble: {
    maxWidth: "65%", padding: "8px 12px", borderRadius: 12,
    display: "flex", flexDirection: "column", gap: 2,
  },
  ownBubble: { background: "#3b82f6", borderBottomRightRadius: 4 },
  otherBubble: { background: "#1e293b", borderBottomLeftRadius: 4 },
  sender: { color: "#94a3b8", fontSize: 11, fontWeight: 600 },
  content: { color: "#f8fafc", fontSize: 14, lineHeight: 1.5, wordBreak: "break-word" },
  time: { color: "rgba(248,250,252,0.5)", fontSize: 10, alignSelf: "flex-end" },
  deleted: { color: "#475569", fontSize: 13, fontStyle: "italic", padding: "4px 0" },
  menuBtn: {
    background: "transparent", border: "1px solid #334155", color: "#94a3b8",
    borderRadius: 6, padding: "2px 8px", cursor: "pointer", fontSize: 16,
    lineHeight: 1,
  },
  dropdown: {
    position: "absolute", top: "100%", background: "#1e293b",
    border: "1px solid #334155", borderRadius: 8, zIndex: 100,
    display: "flex", flexDirection: "column", minWidth: 160, overflow: "hidden",
  },
  dropdownItem: {
    background: "transparent", border: "none", color: "#f1f5f9",
    padding: "10px 14px", cursor: "pointer", fontSize: 13, textAlign: "left",
  },
};
