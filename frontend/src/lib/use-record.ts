"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";

/** The open record lives in the URL (`?id=`), so it can be linked to, shared and closed with Back. */
export function useRecord(param = "id") {
  const id = useSearchParams().get(param);
  const pathname = usePathname();
  const router = useRouter();
  return {
    id,
    open: (value: string) => router.push(`${pathname}?${param}=${encodeURIComponent(value)}`, { scroll: false }),
    close: () => router.push(pathname, { scroll: false }),
  };
}
