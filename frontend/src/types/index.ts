// Central type definitions — mirrors the Pydantic schemas on the backend.
// TypeScript types = compile-time safety. If API response changes and you
// forget to update the type here, TypeScript errors at build time.

export interface User {
  id: number;
  email: string;
  username: string;
  bio?: string | null;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface Member {
  id: number;
  username: string;
  email: string;
  is_active: boolean;
  role: "admin" | "member";
}

export interface Room {
  id: number;
  name: string;
  is_group: boolean;
  created_at: string;
  member_count: number;
  unread_count: number;
}

export interface Message {
  id: number;
  content: string;
  room_id: number;
  sender_id: number | null;
  sender_username: string | null;
  is_deleted: boolean;
  read_at: string | null;
  created_at: string;
}

// WebSocket event types — must match app/schemas/message.py WebSocketEvent
export type WSEventType =
  | "message.new"
  | "message.deleted"
  | "message.typing"
  | "message.read"
  | "user.joined"
  | "user.left"
  | "user.typing"
  | "pong";

export interface WSEvent {
  event: WSEventType;
  message_id?: number;
  room_id?: number;
  content?: string;
  sender_id?: number;
  sender_username?: string;
  created_at?: string;
}

// Outgoing WS message (client → server)
export interface WSMessage {
  event: "message.send" | "message.typing" | "message.read" | "ping";
  room_id?: number;
  content?: string;
  message_id?: number;
}
