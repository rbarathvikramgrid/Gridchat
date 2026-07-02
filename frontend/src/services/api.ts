/**
 * api.ts — Axios instance with JWT interceptor.
 *
 * WHY AXIOS INTERCEPTORS?
 * Without interceptor: every API call needs to manually add the Authorization header.
 * With interceptor: one function runs before EVERY request and adds the header.
 * Same pattern as middleware on the backend.
 */

import axios from "axios";

const API_URL = import.meta.env.VITE_API_URL || `http://${window.location.hostname}:8000`;

const api = axios.create({
  baseURL: `${API_URL}/api/v1`,
  headers: { "Content-Type": "application/json" },
});

// Request interceptor: automatically add JWT to every request
api.interceptors.request.use((config) => {
  const token = localStorage.getItem("access_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Response interceptor: handle 401 globally (token expired → redirect to login)
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem("access_token");
      window.location.href = "/login";
    }
    return Promise.reject(error);
  }
);

export default api;
