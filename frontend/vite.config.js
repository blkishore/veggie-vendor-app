import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

const disablePwa = process.env.VITE_DISABLE_PWA === "true";

// Emit a self-destructing cleanup sw.js in native APK builds so phones upgrading
// in-place from older PWA-enabled APKs drop the old Workbox precache immediately.
function cleanupServiceWorkerPlugin() {
  return {
    name: "cleanup-service-worker",
    generateBundle() {
      this.emitFile({
        type: "asset",
        fileName: "sw.js",
        source: [
          'self.addEventListener("install", () => {',
          "  self.skipWaiting();",
          "});",
          'self.addEventListener("activate", (event) => {',
          "  event.waitUntil(",
          "    caches.keys()",
          "      .then((keys) => Promise.all(keys.map((key) => caches.delete(key))))",
          "      .then(() => self.registration.unregister())",
          '      .then(() => self.clients.matchAll({ type: "window", includeUncontrolled: true }))',
          "      .then((clients) => {",
          "        clients.forEach((client) => {",
          "          if (client.navigate) client.navigate(client.url);",
          "        });",
          "      })",
          "  );",
          "});",
          "",
        ].join("\n"),
      });
    },
  };
}

export default defineConfig({
  plugins: [
    react(),
    ...(disablePwa
      ? [cleanupServiceWorkerPlugin()]
      : [
          VitePWA({
      selfDestroying: true,
      registerType: "autoUpdate",
      manifest: {
        name: "Veggie Vendor App",
        short_name: "VeggieApp",
        description: "Manage local produce sales, customer orders, and tomorrow's purchasing plan.",
        theme_color: "#173c2c",
        background_color: "#f5f7f3",
        display: "standalone",
        icons: [
          {
            src: "/pwa-192.png",
            sizes: "192x192",
            type: "image/png",
          },
          {
            src: "/pwa-512.png",
            sizes: "512x512",
            type: "image/png",
          },
          {
            src: "/pwa-192.svg",
            sizes: "192x192",
            type: "image/svg+xml",
          },
          {
            src: "/pwa-512.svg",
            sizes: "512x512",
            type: "image/svg+xml",
          },
        ],
        shortcuts: [
          {
            name: "Vendor dashboard",
            short_name: "Vendor",
            url: "/vendor",
            description: "Open the vendor dashboard",
          },
          {
            name: "Customer ordering",
            short_name: "Customer",
            url: "/customer",
            description: "Start a customer order",
          },
        ],
      },
      workbox: {
        cleanupOutdatedCaches: true,
        skipWaiting: true,
        clientsClaim: true,
        navigateFallbackDenylist: [/^\/api/, /^\/agent/, /^\/mcp/],
        globPatterns: ["**/*.{js,css,html,png,svg,ico,json}"],
      },
    }),
        ]),
  ],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:5000",
      "/agent": "http://127.0.0.1:8000",
      "/mcp": "http://127.0.0.1:8000",
    },
  },
});
