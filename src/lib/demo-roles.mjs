export const DEMO_ROLES = ["admin", "manager", "approver", "requester", "auditor"];

export function availableDemoRoles(config) {
  if (config?.enabled !== true || !Array.isArray(config.roles)) return [];
  const allowed = new Set(config.roles.map((item) => typeof item === "string" ? item : item?.role));
  return DEMO_ROLES.filter((role) => allowed.has(role)).map((role) => ({
    role,
    label: config.roles.find((item) => (typeof item === "string" ? item : item?.role) === role)?.label || role,
  }));
}

export function roleCanAccessPath(pathname, permissions) {
  const required = pathname.startsWith("/approvals") ? "approvals:read"
    : pathname.startsWith("/exceptions") || pathname.startsWith("/analytics") ? "exceptions:read"
      : pathname.startsWith("/audit") ? "audit:read"
        : null;
  return !required || permissions.includes(required);
}
