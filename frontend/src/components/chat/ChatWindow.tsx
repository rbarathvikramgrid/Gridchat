import React, { useState, useEffect, useRef, useCallback } from "react";
import EmojiPicker, { EmojiClickData } from "emoji-picker-react";
import { useChatStore } from "../../store/chatStore";
import { useAuthStore } from "../../store/authStore";
import { useWebSocket } from "../../hooks/useWebSocket";
import MessageBubble from "./MessageBubble";
import TypingIndicator from "./TypingIndicator";
import MembersList from "./MembersList";
import { Message } from "../../types";
import api from "../../services/api";

interface Props {
  roomId: number;
  roomName: string;
}

export default function ChatWindow({ roomId, roomName }: Props) {
  const [inputText, setInputText] = useState("");
  const [showMembers, setShowMembers] = useState(false);
  const [showEmoji, setShowEmoji] = useState(false);
  const [showSearch, setShowSearch] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<Message[]>([]);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const onEmojiClick = useCallback((emojiData: EmojiClickData) => {
    setInputText((prev) => prev + emojiData.emoji);
    setShowEmoji(false);
  }, []);

  const handleSearch = useCallback(async (q: string) => {
    setSearchQuery(q);
    if (!q.trim()) { setSearchResults([]); return; }
    const res = await api.get<Message[]>("/messages/search", { params: { room_id: roomId, q } });
    setSearchResults(res.data);
  }, [roomId]);

  const messages = useChatStore((s) => s.messages[roomId] || []);
  const hasMore = useChatStore((s) => s.hasMore[roomId] ?? false);
  const loadMoreMessages = useChatStore((s) => s.loadMoreMessages);
  const typingUsers = useChatStore((s) => s.typingUsers[roomId] || new Set());
  const currentUser = useAuthStore((s) => s.user);
  const messagesAreaRef = useRef<HTMLDivElement>(null);
  const loadingMoreRef = useRef(false);

  const { sendMessage, sendTyping } = useWebSocket(roomId);

  // Auto-scroll to bottom only when a new message arrives (not when loading older ones)
  const prevLengthRef = useRef(0);
  useEffect(() => {
    const area = messagesAreaRef.current;
    const grew = messages.length > prevLengthRef.current;
    prevLengthRef.current = messages.length;
    if (!area || !grew) return;
    // If the new message was appended (newest), scroll to bottom
    // If older messages were prepended, preserve scroll position
    const wasAtBottom = area.scrollHeight - area.scrollTop - area.clientHeight < 100;
    if (wasAtBottom || messages.length <= 25) {
      messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages]);

  // Load older messages when user scrolls to the top
  const handleScroll = useCallback(async () => {
    const area = messagesAreaRef.current;
    if (!area || !hasMore || loadingMoreRef.current) return;
    if (area.scrollTop > 80) return;
    loadingMoreRef.current = true;
    const prevHeight = area.scrollHeight;
    await loadMoreMessages(roomId);
    // Restore scroll position so view doesn't jump
    requestAnimationFrame(() => {
      area.scrollTop = area.scrollHeight - prevHeight;
      loadingMoreRef.current = false;
    });
  }, [hasMore, loadMoreMessages, roomId]);

  const handleSend = useCallback(() => {
    if (!inputText.trim()) return;
    const sent = sendMessage(inputText.trim());
    if (sent) setInputText("");
    else alert("Connection lost. Please wait for reconnection.");
  }, [inputText, sendMessage]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    } else {
      // Notify room that this user is typing
      sendTyping();
    }
  };

  const typingList = Array.from(typingUsers).filter((u) => u !== currentUser?.username);

  return (
    <div style={styles.container}>
      {/* Header */}
      <div style={styles.header}>
        <span style={styles.roomName}>{roomName}</span>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <button
            onClick={() => { setShowSearch((v) => !v); setSearchResults([]); setSearchQuery(""); }}
            style={{ ...styles.membersBtn, background: showSearch ? "#3b82f620" : "transparent" }}
            title="Search messages"
          >
            🔍 Search
          </button>
          <button
            onClick={() => setShowMembers((v) => !v)}
            style={{ ...styles.membersBtn, background: showMembers ? "#3b82f620" : "transparent" }}
            title="Toggle members list"
          >
            👥 Members
          </button>
        </div>
      </div>

      {/* Search panel */}
      {showSearch && (
        <div style={styles.searchBar}>
          <input
            autoFocus
            value={searchQuery}
            onChange={(e) => handleSearch(e.target.value)}
            placeholder="Search messages…"
            style={styles.searchInput}
          />
          {searchResults.length > 0 && (
            <div style={styles.searchResults}>
              {searchResults.map((msg) => (
                <div key={msg.id} style={styles.searchResult}>
                  <span style={styles.searchSender}>{msg.sender_username}</span>
                  <span style={styles.searchContent}>{msg.content}</span>
                  <span style={styles.searchTime}>
                    {new Date(msg.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                  </span>
                </div>
              ))}
            </div>
          )}
          {searchQuery && searchResults.length === 0 && (
            <div style={styles.searchEmpty}>No messages found</div>
          )}
        </div>
      )}

      {/* Body: messages + optional members panel */}
      <div style={styles.body}>
        <div style={styles.chatSide}>
          {/* Messages */}
          <div ref={messagesAreaRef} style={styles.messagesArea} onScroll={handleScroll}>
            {hasMore && (
              <div style={styles.loadMore}>scroll up for older messages</div>
            )}
            {messages.map((msg) => (
              <MessageBubble
                key={msg.id}
                message={msg}
                isOwn={msg.sender_id === currentUser?.id}
              />
            ))}
            {typingList.length > 0 && <TypingIndicator usernames={typingList} />}
            <div ref={messagesEndRef} />
          </div>

          {/* Input */}
          <div style={styles.inputArea}>
            {showEmoji && (
              <div style={styles.emojiPopup}>
                <EmojiPicker onEmojiClick={onEmojiClick} height={380} width={320} />
              </div>
            )}
            <div style={styles.inputRow}>
              <button
                onClick={() => setShowEmoji((v) => !v)}
                style={{ ...styles.emojiBtn, background: showEmoji ? "#3b82f620" : "transparent" }}
                title="Emoji"
              >
                😊
              </button>
              <textarea
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="Type a message… (Enter to send, Shift+Enter for newline)"
                style={styles.textarea}
                rows={1}
              />
              <button onClick={handleSend} style={styles.sendBtn} disabled={!inputText.trim()}>
                Send
              </button>
            </div>
          </div>
        </div>

        {showMembers && <MembersList roomId={roomId} />}
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  container: {
    display: "flex", flexDirection: "column",
    height: "100vh", background: "#0f172a",
  },
  header: {
    display: "flex", alignItems: "center", justifyContent: "space-between",
    padding: "14px 20px", borderBottom: "1px solid #1e293b",
    background: "#1e293b", flexShrink: 0,
  },
  roomName: { color: "#f8fafc", fontWeight: 600, fontSize: 16 },
  membersBtn: {
    color: "#94a3b8", border: "1px solid #334155", borderRadius: 6,
    padding: "4px 12px", cursor: "pointer", fontSize: 13,
  },
  body: {
    display: "flex", flex: 1, overflow: "hidden",
  },
  chatSide: {
    display: "flex", flexDirection: "column", flex: 1, overflow: "hidden",
  },
  messagesArea: {
    flex: 1, overflowY: "auto", padding: "20px 16px",
    display: "flex", flexDirection: "column", gap: 6,
  },
  inputArea: {
    position: "relative", borderTop: "1px solid #1e293b", background: "#1e293b",
  },
  emojiPopup: {
    position: "absolute", bottom: "100%", left: 8, zIndex: 200,
  },
  inputRow: {
    display: "flex", gap: 8, padding: "12px 16px",
  },
  emojiBtn: {
    border: "1px solid #334155", borderRadius: 8, padding: "0 10px",
    cursor: "pointer", fontSize: 18, flexShrink: 0,
  },
  textarea: {
    flex: 1, background: "#0f172a", border: "1px solid #334155",
    borderRadius: 8, color: "#f8fafc", padding: "10px 12px",
    fontSize: 14, resize: "none", outline: "none",
    fontFamily: "inherit",
  },
  sendBtn: {
    background: "#3b82f6", color: "#fff", border: "none",
    borderRadius: 8, padding: "0 20px", cursor: "pointer",
    fontWeight: 600, fontSize: 14,
  },
  searchBar: {
    background: "#1e293b", borderBottom: "1px solid #334155",
    padding: "10px 16px", display: "flex", flexDirection: "column", gap: 8,
    flexShrink: 0,
  },
  searchInput: {
    background: "#0f172a", border: "1px solid #334155", borderRadius: 8,
    color: "#f8fafc", padding: "8px 12px", fontSize: 14, outline: "none",
    width: "100%", boxSizing: "border-box" as const, fontFamily: "inherit",
  },
  searchResults: {
    display: "flex", flexDirection: "column", gap: 4, maxHeight: 200, overflowY: "auto",
  },
  searchResult: {
    display: "flex", gap: 8, alignItems: "baseline",
    background: "#0f172a", borderRadius: 6, padding: "6px 10px",
  },
  searchSender: { color: "#3b82f6", fontSize: 12, fontWeight: 600, flexShrink: 0 },
  searchContent: { color: "#cbd5e1", fontSize: 13, flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" as const },
  searchTime: { color: "#475569", fontSize: 11, flexShrink: 0 },
  searchEmpty: { color: "#475569", fontSize: 13, padding: "4px 0" },
  loadMore: {
    textAlign: "center" as const, color: "#475569", fontSize: 12,
    padding: "8px 0 4px", userSelect: "none" as const,
  },
};
