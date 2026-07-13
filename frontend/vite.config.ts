import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

// The production bundle only loads an external module script (no inline
// scripts), so a strict script-src is safe and blocks injected/inline scripts
// — the exfiltration path for the localStorage access token. Injected only at
// build time; the dev server needs an inline react-refresh preamble, so dev is
// left untouched. connect-src/img-src/style-src are intentionally unset so API
// calls, data: images and runtime inline styles keep working across deploys.
// frame-ancestors is ignored inside <meta http-equiv> CSPs — set it as an HTTP
// response header at deploy time instead.
const productionCsp = "script-src 'self'; object-src 'none'; base-uri 'self'";

function buildTimeCspMeta(): Plugin {
  return {
    name: "build-time-csp-meta",
    apply: "build",
    transformIndexHtml(html) {
      return html.replace(
        "</title>",
        `</title>\n    <meta http-equiv="Content-Security-Policy" content="${productionCsp}" />`,
      );
    },
  };
}

export default defineConfig({
  plugins: [react(), buildTimeCspMeta()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
  },
});
