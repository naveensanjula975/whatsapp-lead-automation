import type { MetadataRoute } from "next";

/** Keeps private pages out of search results. Access control is separate. */
export default function robots(): MetadataRoute.Robots {
  return { rules: { userAgent: "*", allow: "/", disallow: ["/app", "/admin", "/invite"] } };
}
