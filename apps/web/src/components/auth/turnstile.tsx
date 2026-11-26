"use client";

import Script from "next/script";
import { useEffect, useRef, useState } from "react";

/** The parts of Cloudflare's Turnstile browser API that we use. */
interface TurnstileApi {
  render(
    container: HTMLElement,
    options: {
      sitekey: string;
      callback: (token: string) => void;
      "error-callback": () => void;
      "expired-callback": () => void;
      theme: "auto" | "light" | "dark";
      size: "normal" | "flexible" | "compact";
      action?: string;
    },
  ): string;
  reset(widgetId: string): void;
  remove(widgetId: string): void;
}

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

const SCRIPT_URL = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";

interface TurnstileProps {
  siteKey: string;
  /** A fresh token when the check passes; null when it expires or is reset. */
  onToken: (token: string | null) => void;
  /** The check failed or could not load. */
  onError: () => void;
  /** Bump this number to get a new token (each token can be used once). */
  resetSignal?: number;
}

/**
 * Cloudflare Turnstile, the "are you a person?" check in front of anonymous demo sessions (D8).
 *
 * Usually it passes on its own without a puzzle. It only hands us a token; Supabase Auth sends
 * that token to Cloudflare to verify, so the real check happens on the server, not here.
 * Loaded straight from Cloudflare (no npm package) and rendered "explicitly" into our own div so
 * React controls when it appears and goes.
 */
export function Turnstile({ siteKey, onToken, onError, resetSignal = 0 }: TurnstileProps) {
  const container = useRef<HTMLDivElement>(null);
  const widgetId = useRef<string | null>(null);
  const [ready, setReady] = useState(false);
  // Keep the latest callbacks without re-rendering the widget whenever they change.
  const handlers = useRef({ onToken, onError });
  useEffect(() => {
    handlers.current = { onToken, onError };
  });

  // `onReady` below fires on every mount, including when the script is already on the page from
  // an earlier visit, so `ready` covers client-side navigation back to this page too.
  useEffect(() => {
    if (!ready || !container.current || !window.turnstile) return;
    const api = window.turnstile;
    widgetId.current = api.render(container.current, {
      sitekey: siteKey,
      action: "demo",
      theme: "auto",
      size: "flexible",
      callback: (token) => handlers.current.onToken(token),
      "error-callback": () => {
        handlers.current.onToken(null);
        handlers.current.onError();
      },
      "expired-callback": () => handlers.current.onToken(null),
    });
    return () => {
      if (widgetId.current) api.remove(widgetId.current);
      widgetId.current = null;
    };
  }, [ready, siteKey]);

  useEffect(() => {
    if (resetSignal === 0 || !widgetId.current || !window.turnstile) return;
    handlers.current.onToken(null);
    window.turnstile.reset(widgetId.current);
  }, [resetSignal]);

  return (
    <>
      <Script
        src={SCRIPT_URL}
        strategy="afterInteractive"
        onReady={() => setReady(true)}
        onError={() => handlers.current.onError()}
      />
      {/* Fixed height so the page does not jump when the widget appears. */}
      <div ref={container} className="min-h-[65px] w-full max-w-sm" data-testid="turnstile" />
    </>
  );
}
