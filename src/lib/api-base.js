/** Where the API lives: the external URL in a split deployment, otherwise the colocated process (same rule as next.config.mjs). */
export function apiBase(env = process.env) {
  return (env.FLOWFORGE_API_URL || `http://127.0.0.1:${env.FLOWFORGE_API_PORT || 8000}`).replace(/\/+$/, "");
}
