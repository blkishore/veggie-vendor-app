const DB_NAME = "veggie_vendor_offline";
const STORE_NAME = "pending_stock";
const FALLBACK_KEY = "veggie_pending_stock_queue";

function hasIndexedDB() {
  return typeof indexedDB !== "undefined";
}

function openDB() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: "queueId" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function readFallback() {
  if (typeof localStorage === "undefined") return [];
  try {
    return JSON.parse(localStorage.getItem(FALLBACK_KEY) || "[]");
  } catch {
    return [];
  }
}

function writeFallback(items) {
  if (typeof localStorage !== "undefined") {
    localStorage.setItem(FALLBACK_KEY, JSON.stringify(items));
  }
}

export async function enqueueStockEntry(payload) {
  const item = {
    queueId: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    queuedAt: new Date().toISOString(),
    payload,
  };
  if (!hasIndexedDB()) {
    const list = readFallback();
    list.push(item);
    writeFallback(list);
    return item;
  }
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).put(item);
    tx.oncomplete = () => resolve(item);
    tx.onerror = () => reject(tx.error);
  });
}

export async function listQueuedStockEntries() {
  if (!hasIndexedDB()) {
    return readFallback();
  }
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readonly");
    const req = tx.objectStore(STORE_NAME).getAll();
    req.onsuccess = () => resolve(req.result || []);
    req.onerror = () => reject(req.error);
  });
}

export async function removeQueuedStockEntry(queueId) {
  if (!hasIndexedDB()) {
    writeFallback(readFallback().filter((item) => item.queueId !== queueId));
    return;
  }
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).delete(queueId);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function flushStockQueue(submitFn) {
  const entries = await listQueuedStockEntries();
  let synced = 0;
  let failed = 0;
  for (const entry of entries) {
    try {
      await submitFn(entry.payload);
      await removeQueuedStockEntry(entry.queueId);
      synced += 1;
    } catch {
      failed += 1;
      break;
    }
  }
  return { synced, remaining: entries.length - synced, failed };
}
