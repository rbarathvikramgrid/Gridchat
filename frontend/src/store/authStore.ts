/**
 * authStore.ts — Authentication state management with Zustand.
 *
 * WHY ZUSTAND OVER REACT CONTEXT?
 * Context: every component subscribed to the context re-renders on any change.
 * Zustand: only components that use the SPECIFIC slice they subscribed to re-render.
 * For a chat app with frequent updates, this matters significantly.
 *
 * MEMORY: Zustand store is a singleton JS object. ~1KB for user state.
 * Cleared on page reload (localStorage holds the token for persistence).
 */

import { create } from "zustand";
import { User, TokenResponse } from "../types";
import api from "../services/api";

interface AuthState {
  user: User | null;
  token: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;

  login: (email: string, password: string) => Promise<void>;
  register: (email: string, username: string, password: string) => Promise<void>;
  logout: () => void;
  loadFromStorage: () => void;
  setUser: (user: User) => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  token: null,
  isAuthenticated: false,
  isLoading: false,

  login: async (email, password) => {
    set({ isLoading: true });
    try {
      // OAuth2PasswordRequestForm expects form data, not JSON
      const formData = new FormData();
      formData.append("username", email);  // OAuth2 spec: field is "username"
      formData.append("password", password);

      const response = await api.post<TokenResponse>("/auth/login", formData, {
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
      });

      const { access_token, user } = response.data;
      localStorage.setItem("access_token", access_token);
      set({ user, token: access_token, isAuthenticated: true });
    } finally {
      set({ isLoading: false });
    }
  },

  register: async (email, username, password) => {
    set({ isLoading: true });
    try {
      const response = await api.post<TokenResponse>("/auth/register", {
        email, username, password,
      });
      const { access_token, user } = response.data;
      localStorage.setItem("access_token", access_token);
      set({ user, token: access_token, isAuthenticated: true });
    } finally {
      set({ isLoading: false });
    }
  },

  logout: () => {
    localStorage.removeItem("access_token");
    set({ user: null, token: null, isAuthenticated: false });
  },

  setUser: (user) => set({ user }),

  loadFromStorage: () => {
    // On app load, check if a token exists in localStorage
    const token = localStorage.getItem("access_token");
    if (token) {
      // Restore minimal state — the /me endpoint will refresh user data
      set({ token, isAuthenticated: true });
      api.get<User>("/auth/me").then((res) => {
        set({ user: res.data });
      }).catch(() => {
        // Token expired or invalid → clear it
        localStorage.removeItem("access_token");
        set({ token: null, isAuthenticated: false });
      });
    }
  },
}));
