import { defineConfig, loadEnv } from "vite";
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  const browserDemo = env.VITE_BROWSER_DEMO === "true";
  return {
    base: browserDemo ? "/linkgen-vibe-demo/" : "/vibe/",
    cacheDir: "./.vite-cache",
    server: {
      host: "127.0.0.1",
      port: 4318,
      strictPort: true,
      proxy: {
        "/api/v1/events/": {
          target: process.env.VIBE_API_ORIGIN ?? "http://127.0.0.1:4317",
        },
      },
    },
  };
});
