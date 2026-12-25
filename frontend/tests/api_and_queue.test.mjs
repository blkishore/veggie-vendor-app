import test from "node:test";
import assert from "node:assert/strict";
import { ApiError, api } from "../src/api.js";
import {
  enqueueStockEntry,
  flushStockQueue,
  listQueuedStockEntries,
} from "../src/utils/offlineQueue.js";
import { translate } from "../src/utils/localization.js";

function installMemoryStorage() {
  const store = new Map();
  globalThis.localStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  };
  return store;
}

test("api.setAuthToken injects Bearer header and maps server errors cleanly", async () => {
  installMemoryStorage();
  const calls = [];
  const origFetch = globalThis.fetch;
  try {
    api.setAuthToken("jwt-token-123");
    assert.equal(api.hasAuthToken(), true);

    globalThis.fetch = async (url, init) => {
      calls.push({ url, init });
      return new Response(JSON.stringify({ user: { id: 1, role: "vendor" } }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    };
    const me = await api.me();
    assert.equal(me.user.role, "vendor");
    assert.equal(calls[0].init.cache, "no-store");
    assert.equal(calls[0].init.headers.Authorization, "Bearer jwt-token-123");
    assert.equal(calls[0].init.headers["Content-Type"], "application/json");

    // Mapped error code -> friendly ApiError
    globalThis.fetch = async () =>
      new Response(JSON.stringify({ error: "insufficient_stock" }), {
        status: 400,
        headers: { "Content-Type": "application/json" },
      });
    await assert.rejects(
      () => api.createOrder({ vendor_id: 1, items: [] }),
      (err) => err instanceof ApiError && err.status === 400 && err.code === "insufficient_stock" && /stock/i.test(err.message)
    );

    // Network TypeError -> friendly connection error
    globalThis.fetch = async () => {
      throw new TypeError("Failed to fetch");
    };
    await assert.rejects(
      () => api.listVendors(),
      (err) => err instanceof ApiError && /connect/i.test(err.message)
    );
  } finally {
    api.setAuthToken(null);
    globalThis.fetch = origFetch;
  }
});

test("api.streamAssistant parses SSE frames (step, trace, answer, done)", async () => {
  const origFetch = globalThis.fetch;
  try {
    api.setAuthToken("jwt-sse");
    const ssePayload = [
      'event: step\ndata: {"stage":"guard_and_route"}\n\n',
      'event: trace\ndata: {"node":"profit_node","latency_ms":1.2}\n\n',
      'event: answer\ndata: {"status":"completed","answer":"Net profit ₹200"}\n\n',
      "event: done\ndata: {}\n\n",
    ].join("");

    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode(ssePayload.slice(0, 45)));
        controller.enqueue(encoder.encode(ssePayload.slice(45)));
        controller.close();
      },
    });

    globalThis.fetch = async () =>
      new Response(stream, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      });

    const events = [];
    await api.streamAssistant(1, "How did today go?", (eventName, data) => {
      events.push({ eventName, data });
    });

    assert.deepEqual(
      events.map((e) => e.eventName),
      ["step", "trace", "answer", "done"]
    );
    assert.equal(events[2].data.answer, "Net profit ₹200");
  } finally {
    api.setAuthToken(null);
    globalThis.fetch = origFetch;
  }
});

test("api.streamAssistant maps network failures to a friendly ApiError", async () => {
  const origFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => {
      throw new TypeError("Failed to fetch");
    };
    await assert.rejects(
      () => api.streamAssistant(1, "How did today go?", () => {}),
      (err) => err instanceof ApiError && /connect/i.test(err.message)
    );
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("offlineQueue retains failed entries on partial flush failure and survives corrupt storage", async () => {
  const store = installMemoryStorage();
  store.set("veggie_pending_stock_queue", "{not-valid-json");
  assert.deepEqual(await listQueuedStockEntries(), []);

  await enqueueStockEntry({ vendor_id: 1, product_id: 1, purchased_qty: 5 });
  await enqueueStockEntry({ vendor_id: 1, product_id: 2, purchased_qty: 8 });

  let attempts = 0;
  const res = await flushStockQueue(async () => {
    attempts += 1;
    if (attempts === 2) throw new Error("offline");
  });
  assert.equal(res.synced, 1);
  assert.equal(res.failed, 1);
  assert.equal(res.remaining, 1);

  const remaining = await listQueuedStockEntries();
  assert.equal(remaining.length, 1);
  assert.equal(remaining[0].payload.product_id, 2);
});

test("localization translates core vendor, customer, and support keys across EN/TA/HI", () => {
  for (const lang of ["en", "ta", "hi"]) {
    for (const key of [
      "app.title",
      "auth.signIn",
      "overview.heading",
      "products.heading",
      "orders.heading",
      "customer.placeOrder",
      "support.submitBtn",
      "tracking.stage.delivered",
    ]) {
      const value = translate(lang, key);
      assert.ok(value && value !== key, `Missing ${lang} translation for ${key}`);
    }
  }
});
