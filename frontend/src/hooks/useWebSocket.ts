/**
 * useWebSocket.ts — Custom React hook managing the WebSocket connection.
 *
 * WHY A CUSTOM HOOK?
 *   Encapsulates all WebSocket lifecycle logic:
 *   - Connect on room join / token available
 *   - Receive events → dispatch to Zustand store
 *   - Send messages / typing indicators
 *   - Reconnect with exponential backoff on disconnect
 *   - Ping every 30s to keep connection alive through proxies
 *   - Cleanup on unmount (critical — leaks if forgotten)
 *
 *   Any component that needs WS: `const { sendMessage } = useWebSocket(roomId)`
 *   The hook manages the socket; the component just calls sendMessage().
 *
 * WEBSOCKET RECONNECTION:
 *   Networks drop. Laptops sleep. Proxies time out.
 *   Without reconnection: user sends a message → silence → refreshes page to fix.
 *   With reconnection: transparent recovery in background, user notices nothing.
 *
 * MEMORY:
 *   One WebSocket object per connected room (~10KB).
 *   useRef stores the socket without triggering re-renders (unlike useState).
 *   Cleanup on unmount prevents socket from persisting after component is gone.
 */

import { useEffect, useRef, useCallback } from "react";
import { useChatStore } from "../store/chatStore";
import { useAuthStore } from "../store/authStore";
import { WSEvent, WSMessage } from "../types";

const WS_URL = import.meta.env.VITE_WS_URL || `ws://${window.location.hostname}:8000`;

export function useWebSocket(roomId: number | null) {
  // useRef: stores the WebSocket without triggering re-renders when it changes
  const socketRef = useRef<WebSocket | null>(null);
  // Track reconnect attempt number for exponential backoff
  const reconnectAttemptRef = useRef(0);
  const pingIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const handleWSEvent = useChatStore((state) => state.handleWSEvent);
  const logout = useAuthStore((state) => state.logout);

  const connect = useCallback(() => {
    if (!roomId) return;

    const token = localStorage.getItem("access_token");
    if (!token) return;

    // URL: ws://localhost:8000/ws/{room_id}?token=<JWT>
    // Token in query param because browser WS API can't set custom headers
    const url = `${WS_URL}/ws/${roomId}?token=${token}`;
    const ws = new WebSocket(url);
    socketRef.current = ws;

    ws.onopen = () => {
      console.log(`[WS] Connected to room ${roomId}`);
      reconnectAttemptRef.current = 0; // reset backoff counter on successful connect

      // Ping every 30s to keep the connection alive through proxies (AWS ALB, Nginx)
      // that close idle WebSocket connections after 60s
      pingIntervalRef.current = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ event: "ping" }));
        }
      }, 30_000);
    };

    ws.onmessage = (event) => {
      try {
        const data: WSEvent = JSON.parse(event.data);
        // Route to Zustand store — updates React state, triggers re-renders
        handleWSEvent(data);
      } catch (e) {
        console.error("[WS] Failed to parse message:", e);
      }
    };

    ws.onclose = (event) => {
      console.log(`[WS] Disconnected (code: ${event.code})`);
      if (pingIntervalRef.current) clearInterval(pingIntervalRef.current);

      // Token expired or invalid — clear auth and redirect to login
      if (event.code === 4001) { logout(); window.location.href = "/login"; return; }
      // Don't reconnect on intentional close (4003=not member, 1000=normal)
      if (event.code === 4003 || event.code === 1000) return;

      // Exponential backoff: 1s, 2s, 4s, 8s, max 30s
      // WHY: Don't hammer a server that's down. Give it time to recover.
      const delay = Math.min(1000 * 2 ** reconnectAttemptRef.current, 30_000);
      reconnectAttemptRef.current++;
      console.log(`[WS] Reconnecting in ${delay}ms (attempt ${reconnectAttemptRef.current})`);
      setTimeout(connect, delay);
    };

    ws.onerror = (error) => {
      console.error("[WS] Error:", error);
      ws.close(); // triggers onclose → reconnect logic
    };
  }, [roomId, handleWSEvent, logout]);

  useEffect(() => {
    connect();

    // Cleanup: close WS when component unmounts or roomId changes
    // Without this: leaving a room keeps a ghost socket open, receiving messages forever
    return () => {
      if (pingIntervalRef.current) clearInterval(pingIntervalRef.current);
      if (socketRef.current) {
        socketRef.current.close(1000, "Component unmounted");
        socketRef.current = null;
      }
    };
  }, [connect]);

  /**
   * Sends a message to the server over the WebSocket.
   * Returns false if the socket is not open (e.g., reconnecting).
   */
  const sendMessage = useCallback((content: string): boolean => {
    const ws = socketRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;

    const msg: WSMessage = { event: "message.send", room_id: roomId!, content };
    ws.send(JSON.stringify(msg));
    return true;
  }, [roomId]);

  /**
   * Sends a typing indicator event. Called on every keypress.
   * Debounce in the component so we don't flood the server.
   */
  const sendTyping = useCallback(() => {
    const ws = socketRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ event: "message.typing", room_id: roomId }));
  }, [roomId]);

  return { sendMessage, sendTyping };
}
