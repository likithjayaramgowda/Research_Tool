import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { expect, test, type APIRequestContext } from "@playwright/test";

import { ANONYMOUS_STATE, API_PORT, TURNSTILE_TEST_TOKEN } from "./support/env";
import { anonKey, sessionFromCookies, supabaseUrl } from "./support/supabase";

// Realtime must respect the papers policy (D31): nobody hears of a paper they could not read.
// No page is involved. Each listener subscribes to every change on the table, as someone trying
// to overhear would.

interface Heard {
  event: string;
  id: string;
}

interface Listener {
  client: SupabaseClient;
  heard: Heard[];
}

async function listen(token: string | null): Promise<Listener> {
  const client = createClient(supabaseUrl(), anonKey(), {
    auth: { persistSession: false, autoRefreshToken: false },
    ...(token ? { accessToken: async () => token } : {}),
  });
  const heard: Heard[] = [];
  if (token) await client.realtime.setAuth(token);
  await new Promise<void>((ready, failed) => {
    const limit = setTimeout(() => failed(new Error("never subscribed")), 30_000);
    client
      .channel(`overhear-${crypto.randomUUID()}`)
      .on("postgres_changes", { event: "*", schema: "public", table: "papers" }, (change) => {
        const record = (change.eventType === "DELETE" ? change.old : change.new) as { id: string };
        heard.push({ event: change.eventType, id: record.id });
      })
      // Joining is not enough: wait until the database side of the subscription exists.
      .on("system", {}, (message: { extension?: string; status?: string }) => {
        if (message.extension === "postgres_changes" && message.status === "ok") {
          clearTimeout(limit);
          ready();
        }
      })
      .subscribe();
  });
  return { client, heard };
}

async function signIn(email: string): Promise<string> {
  const client = createClient(supabaseUrl(), anonKey(), { auth: { persistSession: false } });
  const { data, error } = await client.auth.signInWithPassword({
    email,
    password: "local-test-password",
    options: { captchaToken: TURNSTILE_TEST_TOKEN },
  });
  if (error || !data.session) throw new Error(`sign-in failed: ${error?.message}`);
  return data.session.access_token;
}

const api = `http://127.0.0.1:${API_PORT}/api/v1`;
const bearer = (token: string) => ({ Authorization: `Bearer ${token}` });

/** Create, rename and delete a paper as its owner. */
async function liveAndDie(request: APIRequestContext, token: string) {
  const created = await request.post(`${api}/uploads/intent`, {
    headers: bearer(token),
    data: { file_name: "overheard.pdf", size: 100, content_type: "application/pdf" },
  });
  expect(created.status()).toBe(201);
  const { paper_id: id } = (await created.json()) as { paper_id: string };
  const renamed = await request.patch(`${supabaseUrl()}/rest/v1/papers?id=eq.${id}`, {
    headers: { apikey: anonKey(), ...bearer(token), Prefer: "return=representation" },
    data: { title: "A private title" },
  });
  expect(renamed.status()).toBe(200);
  return {
    id,
    remove: async () => {
      const gone = await request.delete(`${api}/papers/${id}`, { headers: bearer(token) });
      expect(gone.status()).toBe(200);
    },
  };
}

test(
  "Realtime tells only the owner about a paper, and tells nobody about a deletion",
  {
    tag: "@ci",
  },
  async ({ request, browser }) => {
    test.setTimeout(90_000);
    const [tokenA, tokenB] = await Promise.all([
      signIn("user-a@litlens.test"),
      signIn("user-b@litlens.test"),
    ]);
    const demo = await browser.newContext({ storageState: ANONYMOUS_STATE });
    const tokenDemo = (await sessionFromCookies(await demo.cookies())).access_token;
    await demo.close();

    const a = await listen(tokenA);
    const b = await listen(tokenB);
    const anonymous = await listen(tokenDemo);
    const nobody = await listen(null);
    const about = (listener: Listener, id: string) => listener.heard.filter((h) => h.id === id);
    try {
      const mine = await liveAndDie(request, tokenA);
      // The owner hearing both is the proof that events are flowing at all.
      await expect
        .poll(() => about(a, mine.id).map((h) => h.event), { timeout: 20_000 })
        .toEqual(["INSERT", "UPDATE"]);

      // And B's own paper reaching B proves B's silence about A's is not a dead subscription.
      const theirs = await liveAndDie(request, tokenB);
      await expect
        .poll(() => about(b, theirs.id).map((h) => h.event), { timeout: 20_000 })
        .toEqual(["INSERT", "UPDATE"]);

      await mine.remove();
      await theirs.remove();
      await new Promise((done) => setTimeout(done, 4_000)); // time for anything late to arrive

      expect(about(b, mine.id)).toEqual([]);
      expect(about(a, theirs.id)).toEqual([]);
      for (const outsider of [anonymous, nobody]) {
        expect([...about(outsider, mine.id), ...about(outsider, theirs.id)]).toEqual([]);
      }
      for (const listener of [a, b, anonymous, nobody]) {
        expect(listener.heard.filter((h) => h.event === "DELETE")).toEqual([]);
      }
    } finally {
      await Promise.all([a, b, anonymous, nobody].map((l) => l.client.removeAllChannels()));
    }
  },
);
