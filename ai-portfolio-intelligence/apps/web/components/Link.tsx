"use client";

import NextLink from "next/link";
import type { ComponentProps } from "react";

import { inDesktopShell } from "@/lib/runtime";

/**
 * The desktop shell serves the payload files of client-side navigation as documents,
 * so links there load the full page.
 */
export function Link({ href, onClick, ...rest }: Omit<ComponentProps<typeof NextLink>, "href"> & { href: string }) {
  return (
    <NextLink
      href={href}
      prefetch={false}
      onClick={(event) => {
        onClick?.(event);
        if (!event.defaultPrevented && inDesktopShell()) {
          event.preventDefault();
          window.location.assign(event.currentTarget.href);
        }
      }}
      {...rest}
    />
  );
}

export function securityHref(symbol: string, conId?: number | null): string {
  return `/security/?symbol=${encodeURIComponent(symbol)}${conId ? `&con_id=${conId}` : ""}`;
}
