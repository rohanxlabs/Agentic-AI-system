/** Public metadata only. Backend connection settings stay in server route handlers. */
export const siteConfig = {
  name: "Agentic AI System",
  description: "A measured tool-using agent",
  url: process.env.NEXT_PUBLIC_APP_URL || "http://localhost:3000",
} as const;

export type SiteConfig = typeof siteConfig;
