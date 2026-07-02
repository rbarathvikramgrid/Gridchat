/**
 * chatStore.ts — Chat state: rooms, messages, active room.
 */

import { create } from "zustand";
import { Room, Message, Member, WSEvent } from "../types";
import api from "../services/api";

const PAGE_SIZE = 25;

interface ChatState {
  rooms: Room[];
  activeRoomId: number | null;
  messages: Record<number, Message[]>;
  typingUsers: Record<number, Set<string>>;
  members: Record<number, Member[]>;
  hasMore: Record<number, boolean>; // whether older messages exist for a room

  fetchRooms: () => Promise<void>;
  setActiveRoom: (roomId: number) => void;
  fetchMessages: (roomId: number) => Promise<void>;
  loadMoreMessages: (roomId: number) => Promise<void>;
  fetchMembers: (roomId: number) => Promise<void>;
  addMessage: (message: Message) => void;
  handleWSEvent: (event: WSEvent) => void;
  removeMessageForMe: (messageId: number, roomId: number) => void;
  createRoom: (name: string, isGroup: boolean) => Promise<Room>;
  deleteRoom: (roomId: number) => Promise<void>;
}

export const useChatStore = create<ChatState>((set, get) => ({
  rooms: [],
  activeRoomId: null,
  messages: {},
  typingUsers: {},
  members: {},
  hasMore: {},

  fetchRooms: async () => {
    const response = await api.get<Room[]>("/rooms");
    set({ rooms: response.data });
  },

  setActiveRoom: (roomId) => {
    set({ activeRoomId: roomId });
    if (!get().messages[roomId]) {
      get().fetchMessages(roomId);
    }
    // Mark room as read and clear unread badge
    api.post(`/rooms/${roomId}/read`).catch(() => {});
    set((state) => ({
      rooms: state.rooms.map((r) => r.id === roomId ? { ...r, unread_count: 0 } : r),
    }));
  },

  fetchMembers: async (roomId) => {
    const response = await api.get<Member[]>(`/rooms/${roomId}/members`);
    set((state) => ({ members: { ...state.members, [roomId]: response.data } }));
  },

  fetchMessages: async (roomId) => {
    const response = await api.get<Message[]>(`/messages/rooms/${roomId}`, {
      params: { limit: PAGE_SIZE },
    });
    const chronological = [...response.data].reverse();
    set((state) => ({
      messages: { ...state.messages, [roomId]: chronological },
      hasMore: { ...state.hasMore, [roomId]: response.data.length === PAGE_SIZE },
    }));
  },

  loadMoreMessages: async (roomId) => {
    const oldest = get().messages[roomId]?.[0];
    if (!oldest || !get().hasMore[roomId]) return;
    const response = await api.get<Message[]>(`/messages/rooms/${roomId}`, {
      params: { limit: PAGE_SIZE, before_id: oldest.id },
    });
    const older = [...response.data].reverse();
    set((state) => ({
      messages: { ...state.messages, [roomId]: [...older, ...(state.messages[roomId] || [])] },
      hasMore: { ...state.hasMore, [roomId]: response.data.length === PAGE_SIZE },
    }));
  },

  addMessage: (message) => {
    set((state) => {
      const existing = state.messages[message.room_id] || [];
      if (existing.some((m) => m.id === message.id)) return state;
      return {
        messages: {
          ...state.messages,
          [message.room_id]: [...existing, message],
        },
      };
    });
  },

  handleWSEvent: (event: WSEvent) => {
    switch (event.event) {
      case "message.new": {
        if (event.room_id && event.content) {
          const message: Message = {
            id: event.message_id!,
            content: event.content,
            room_id: event.room_id,
            sender_id: event.sender_id ?? null,
            sender_username: event.sender_username ?? null,
            is_deleted: false,
            read_at: null,
            created_at: event.created_at ?? new Date().toISOString(),
          };
          get().addMessage(message);
          // Increment unread badge if the user is not currently in this room
          if (get().activeRoomId !== event.room_id) {
            set((state) => ({
              rooms: state.rooms.map((r) =>
                r.id === event.room_id ? { ...r, unread_count: r.unread_count + 1 } : r
              ),
            }));
          }
        }
        break;
      }
      case "message.deleted": {
        if (event.message_id && event.room_id) {
          set((state) => ({
            messages: {
              ...state.messages,
              [event.room_id!]: (state.messages[event.room_id!] || []).map((m) =>
                m.id === event.message_id
                  ? { ...m, is_deleted: true, content: "[This message was deleted]" }
                  : m
              ),
            },
          }));
        }
        break;
      }
      case "user.typing": {
        // Update typing indicator (transient state)
        if (event.room_id && event.sender_username) {
          set((state) => {
            const roomTyping = new Set(state.typingUsers[event.room_id!] || []);
            roomTyping.add(event.sender_username!);
            return {
              typingUsers: { ...state.typingUsers, [event.room_id!]: roomTyping },
            };
          });
          // Auto-clear typing indicator after 3 seconds
          setTimeout(() => {
            set((state) => {
              const roomTyping = new Set(state.typingUsers[event.room_id!] || []);
              roomTyping.delete(event.sender_username!);
              return {
                typingUsers: { ...state.typingUsers, [event.room_id!]: roomTyping },
              };
            });
          }, 3000);
        }
        break;
      }
    }
  },

  removeMessageForMe: (messageId, roomId) => {
    set((state) => ({
      messages: {
        ...state.messages,
        [roomId]: (state.messages[roomId] || []).filter((m) => m.id !== messageId),
      },
    }));
  },

  createRoom: async (name, isGroup) => {
    const response = await api.post<Room>("/rooms", { name, is_group: isGroup });
    set((state) => ({ rooms: [response.data, ...state.rooms] }));
    return response.data;
  },

  deleteRoom: async (roomId) => {
    await api.delete(`/rooms/${roomId}`);
    set((state) => ({
      rooms: state.rooms.filter((r) => r.id !== roomId),
      activeRoomId: state.activeRoomId === roomId ? null : state.activeRoomId,
    }));
  },
}));
