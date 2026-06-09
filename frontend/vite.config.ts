import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// API сервер по умолчанию слушает на :8765 (см. README бекенда).
// Прокси избавляет от CORS-вопросов в dev — фронт ходит на /api/v1/*
// относительно :5173, а Vite пробрасывает на бекенд.
const API_TARGET = process.env.VITE_API_TARGET ?? "http://127.0.0.1:8765";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: API_TARGET, changeOrigin: true },
    },
  },
});
