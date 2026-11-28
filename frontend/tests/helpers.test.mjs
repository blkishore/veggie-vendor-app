import test from "node:test";
import assert from "node:assert/strict";
import { formatINR, todayISO } from "../src/api.js";
import { getLocalizedName } from "../src/utils/localization.js";
import {
  enqueueStockEntry,
  flushStockQueue,
  listQueuedStockEntries,
} from "../src/utils/offlineQueue.js";

test("todayISO formats YYYY-MM-DD in local time", () => {
  const today = todayISO(0);
  const tomorrow = todayISO(1);
  assert.match(today, /^\d{4}-\d{2}-\d{2}$/);
  assert.match(tomorrow, /^\d{4}-\d{2}-\d{2}$/);
  assert.notEqual(today, tomorrow);
});

test("formatINR formats currency and guards invalid numbers", () => {
  assert.equal(formatINR("not-a-number"), "—");
  assert.match(formatINR(125.5), /125\.5/);
});

test("getLocalizedName returns Tamil or Hindi with English fallback", () => {
  const item = { name: "Tomato", name_ta: "தக்காளி", name_hi: "टमाटर" };
  assert.equal(getLocalizedName(item, "en"), "Tomato");
  assert.equal(getLocalizedName(item, "ta"), "தக்காளி (Tomato)");
  assert.equal(getLocalizedName(item, "hi"), "टमाटर (Tomato)");
  assert.equal(getLocalizedName({ name: "Carrot" }, "ta"), "Carrot");
});

test("offlineQueue enqueues and flushes stock entries with fallback storage", async () => {
  const store = new Map();
  globalThis.localStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
  };

  await enqueueStockEntry({ vendor_id: 1, product_id: 2, purchased_qty: 5 });
  await enqueueStockEntry({ vendor_id: 1, product_id: 3, sold_qty: 4 });
  assert.equal((await listQueuedStockEntries()).length, 2);

  const submitted = [];
  const result = await flushStockQueue(async (payload) => {
    submitted.push(payload);
  });
  assert.equal(result.synced, 2);
  assert.equal(result.remaining, 0);
  assert.equal(submitted.length, 2);
  assert.equal((await listQueuedStockEntries()).length, 0);
});
