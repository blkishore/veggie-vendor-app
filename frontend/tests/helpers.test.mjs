import test from "node:test";
import assert from "node:assert/strict";
import { formatINR, todayISO } from "../src/api.js";
import { formatQuantityUnit, getLocalizedName, translate } from "../src/utils/localization.js";
import {
  enqueueStockEntry,
  flushStockQueue,
  listQueuedStockEntries,
} from "../src/utils/offlineQueue.js";
import {
  getAvailableVoices,
  pickVoice,
  resolveSpeechLocale,
  speakText,
  stopSpeaking,
} from "../src/utils/voice.js";
import {
  getLastRegisteredPushToken,
  isNativePushSupported,
} from "../src/utils/pushNotifications.js";
import {
  compareSemver,
  evaluateUpdateAvailable,
  getCurrentAppBuild,
  getCurrentAppVersion,
  getNativeAppInfo,
} from "../src/utils/appUpdate.js";
import { mergeAndSortVendors } from "../src/utils/vendorList.js";
import { fallbackBackPath, getNavConfig } from "../src/utils/navigation.js";
import {
  buildDefaultProduceImagePath,
  handleProduceImageError,
  resolveProduceImageUrl,
} from "../src/utils/produceImage.js";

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

test("translate returns localized strings in English, Tamil, and Hindi with interpolation", () => {
  assert.equal(translate("en", "nav.products"), "Products");
  assert.equal(translate("ta", "nav.products"), "பொருட்கள்");
  assert.equal(translate("hi", "nav.products"), "उत्पाद");
  assert.equal(translate("en", "products.countPlural", { count: 3 }), "3 products");
  assert.equal(translate("ta", "products.countPlural", { count: 3 }), "3 பொருட்கள்");
  assert.equal(translate("ta", "chat.actionPause"), "நிறுத்தி வை");
  assert.equal(translate("hi", "chat.autoSpeak"), "जवाब अपने-आप बोलें");
});

test("voice helpers resolve locales, pick best voice, and handle Node/SSR safely", () => {
  assert.equal(resolveSpeechLocale("en"), "en-IN");
  assert.equal(resolveSpeechLocale("ta"), "ta-IN");
  assert.equal(resolveSpeechLocale("hi"), "hi-IN");

  const voices = [
    { name: "Google US English", lang: "en-US", default: true },
    { name: "Google Tamil", lang: "ta-IN", default: false },
    { name: "Lekha", lang: "hi-IN", default: false },
  ];
  assert.equal(pickVoice(voices, "ta")?.name, "Google Tamil");
  assert.equal(pickVoice(voices, "hi", "Google US English")?.name, "Google US English");
  assert.equal(pickVoice(voices, "fr")?.name, "Google US English");
  assert.equal(pickVoice([], "en"), null);

  // SSR safety when window/speechSynthesis are unavailable
  assert.deepEqual(getAvailableVoices(), []);
  assert.equal(speakText("Hello", { lang: "en" }), null);
  assert.doesNotThrow(() => stopSpeaking());
});

test("push notification helpers and vision translations work safely in Node", () => {
  assert.equal(isNativePushSupported(), false);
  assert.equal(getLastRegisteredPushToken(), null);
  assert.equal(translate("en", "vision.addToCatalog"), "Add to catalog");
  assert.equal(translate("ta", "vision.detectedBill"), "மண்டி பில்");
  assert.equal(translate("hi", "vision.detectedProduce"), "सब्ज़ी पहचानी गई");
  assert.equal(translate("en", "messages.cat.order_booking"), "Booking Confirmed");
  assert.equal(translate("ta", "messages.cat.payment"), "கட்டணம்");
  assert.equal(translate("hi", "messages.cat.order_delivered"), "डिलीवर हुआ");
  assert.equal(translate("en", "tracking.stage.out_for_delivery"), "Out for delivery");
  assert.equal(translate("ta", "tracking.stage.out_for_delivery"), "வழியில் உள்ளது");
  assert.equal(translate("hi", "tracking.stage.out_for_delivery"), "रास्ते में है");
  assert.equal(translate("en", "messages.activateWhatsapp"), "Activate WhatsApp Alerts");
  assert.equal(translate("ta", "messages.activateWhatsapp"), "WhatsApp அறிவிப்பை இயக்கு");
  assert.equal(translate("en", "auth.showPassword"), "Show");
  assert.equal(translate("ta", "auth.hidePassword"), "மறை");
  assert.equal(translate("hi", "auth.forgotPassword"), "पासवर्ड भूल गए / रीसेट करें?");
  assert.equal(translate("en", "chat.autoUpdateOnEnter"), "Auto-update today's list on Enter");
  assert.equal(translate("en", "nav.support"), "Support & Feedback");
  assert.equal(translate("ta", "nav.support"), "உதவி & கருத்துகள்");
  assert.equal(translate("hi", "nav.support"), "सहायता व सुझाव");
  assert.equal(translate("en", "orders.viewItems"), "View items");
  assert.equal(translate("en", "orders.tabNew"), "New orders");
  assert.equal(translate("en", "orders.tabPending"), "Pending / Active");
  assert.equal(translate("ta", "overview.colActions"), "செயல்கள்");
  assert.equal(translate("hi", "orders.tabCompleted"), "पूर्ण");
  assert.equal(translate("en", "hint.moreInfo"), "What is this?");
  assert.equal(translate("ta", "hint.gotIt"), "புரிந்தது");
  assert.equal(translate("hi", "hint.costPerKg").length > 10, true);
  assert.equal(formatQuantityUnit(0.25, "kg"), "250g");
  assert.equal(formatQuantityUnit(0.5, "kg"), "500g");
  assert.equal(formatQuantityUnit(1.5, "kg"), "1.5 kg");
  assert.equal(formatQuantityUnit(2, "bunch"), "2 bunch");
  assert.equal(translate("en", "auth.chooseAccountRole").length > 10, true);
  assert.equal(translate("ta", "auth.chooseAccountRole").length > 10, true);
});

test("appUpdate helpers detect newer server build and enforce min_supported_build", async () => {
  assert.equal(compareSemver("1.1.12", "1.1.12"), 0);
  assert.equal(compareSemver("1.2.0", "1.1.99"), 1);
  assert.equal(compareSemver("1.0.8", "1.1.11"), -1);
  assert.equal(getCurrentAppBuild("42"), 42);
  assert.equal(getCurrentAppBuild(""), 0);
  assert.equal(getCurrentAppVersion("1.0.42"), "1.0.42");

  // Installed semver >= latest_version suppresses banner even if build numbers differ
  assert.equal(
    evaluateUpdateAvailable(
      { latest_build: 99, latest_version: "1.1.12" },
      { currentBuild: 12, currentVersion: "1.1.12", isNative: true }
    ).updateAvailable,
    false
  );
  assert.equal(
    evaluateUpdateAvailable(
      { latest_build: 12, latest_version: "1.1.12" },
      { currentBuild: 12, currentVersion: "1.2.0", isNative: true }
    ).updateAvailable,
    false
  );
  const metaFallback = await getNativeAppInfo();
  assert.equal(typeof metaFallback.currentBuild, "number");
  assert.equal(typeof metaFallback.currentVersion, "string");

  // Native Android bridge provides build/version when running inside APK
  const prevWin = globalThis.window;
  globalThis.window = {
    VeggieNativeApp: {
      getBuildNumber: () => 25,
      getVersionName: () => "1.1.25",
    },
  };
  try {
    assert.equal(getCurrentAppBuild(), 25);
    assert.equal(getCurrentAppVersion(), "1.1.25");
    assert.equal(
      evaluateUpdateAvailable({ latest_build: 25, latest_version: "1.1.25" }, { isNative: true }).updateAvailable,
      false
    );
    assert.equal(
      evaluateUpdateAvailable({ latest_build: 26, latest_version: "1.1.26" }, { isNative: true }).updateAvailable,
      true
    );
  } finally {
    globalThis.window = prevWin;
  }

  // No banner in local web dev when currentBuild is 0 or already up to date
  assert.equal(
    evaluateUpdateAvailable({ latest_build: 10, latest_version: "1.0.10" }, { currentBuild: 0, isNative: false }).updateAvailable,
    false
  );
  // Un-stamped native Android APK defaults to build 1 and still detects newer GitHub builds
  assert.equal(
    evaluateUpdateAvailable({ latest_build: 6, latest_version: "1.0.6" }, { currentBuild: 0, isNative: true }).updateAvailable,
    true
  );
  assert.equal(
    evaluateUpdateAvailable({ latest_build: 10, latest_version: "1.0.10" }, { currentBuild: 10 }).updateAvailable,
    false
  );

  // Detects newer APK build cleanly
  const upd = evaluateUpdateAvailable(
    {
      latest_build: 15,
      latest_version: "1.0.15",
      min_supported_build: 12,
      apk_url: "https://github.com/blkishore/veggie-vendor-app/releases/download/apk-latest/veggie-vendor.apk",
    },
    { currentBuild: 10, isNative: true }
  );
  assert.equal(upd.updateAvailable, true);
  assert.equal(upd.forceUpdate, true);
  assert.equal(upd.currentVersion, "1.0.10");
  assert.equal(upd.latestVersion, "1.0.15");
  assert.equal(upd.isNative, true);
  assert.equal(translate("en", "update.downloadBtn"), "Download Update");
  assert.equal(translate("ta", "update.downloadBtn"), "அப்டேட் பதிவிறக்கு");
  assert.equal(translate("hi", "update.downloadBtn"), "अपडेट डाउनलोड करें");
  assert.equal(translate("en", "products.cat.fruits"), "Fruits");
  assert.equal(translate("ta", "products.cat.essentials"), "முட்டை & தினசரி");
  assert.equal(translate("hi", "bill.grandTotal"), "कुल बिल");
  assert.equal(translate("en", "cart.proceedToPayment"), "Proceed to Payment");
  assert.equal(translate("en", "update.upToDate", { version: "1.0.7" }), "Latest version installed (v1.0.7)");
  assert.equal(translate("en", "update.availableTitle", { version: "1.0.8" }), "New app update available (v1.0.8)");
  assert.equal(translate("en", "bill.itemsCount", { count: 4 }), "Items (4)");
  assert.equal(translate("ta", "update.upToDate", { version: "1.0.7" }).includes("1.0.7"), true);
  assert.equal(translate("en", "messages.testPush"), "Test Push");
  assert.equal(translate("ta", "cart.deliveryAddressRequired").length > 0, true);
  assert.equal(translate("hi", "messages.pushNeedsSetup").length > 0, true);
  assert.equal(translate("en", "messages.cat.store_update"), "Store Update");
  assert.equal(translate("en", "messages.cat.catalog_update"), "Catalog & Stock");
  assert.equal(translate("ta", "profile.appVersion").length > 0, true);
  assert.equal(translate("hi", "profile.appVersion").length > 0, true);
  assert.equal(translate("en", "nav.back"), "Back");
  assert.equal(translate("ta", "nav.home").length > 0, true);
  assert.equal(translate("hi", "customer.vendorsCount", { count: 4 }).includes("4"), true);
});

test("mergeAndSortVendors preserves all DB vendors and ranks nearby first", () => {
  const allVendors = [
    { id: 1, name: "Koyambedu Mart", available: true },
    { id: 2, name: "Mylapore Cart", available: false },
    { id: 3, name: "Created Nearby Stall", available: true },
    { id: 4, name: "Adyar Organic", available: true },
  ];
  const nearbyOnlyOne = [
    { id: 3, name: "Created Nearby Stall", available: true, distance_km: 1.2, open_now: true },
  ];

  const merged = mergeAndSortVendors(allVendors, nearbyOnlyOne);
  assert.equal(merged.length, 4);
  assert.equal(merged[0].id, 3);
  assert.equal(merged[0].distance_km, 1.2);
  assert.equal(merged[1].id, 4);
  assert.equal(merged[2].id, 1);
  assert.equal(merged[3].id, 2);
});

test("navigation helpers provide persistent tabs, menu drawer links, and smart back paths", () => {
  assert.equal(fallbackBackPath("/customer/bill", "customer"), "/customer/main");
  assert.equal(fallbackBackPath("/customer/payment", "customer"), "/customer/cart");
  assert.equal(fallbackBackPath("/vendor/orders", "vendor"), "/vendor/overview");
  assert.equal(fallbackBackPath("/profile", "customer"), "/customer/main");
  assert.equal(fallbackBackPath("/profile", "vendor"), "/vendor/overview");
  assert.equal(fallbackBackPath("/support", "vendor"), "/vendor/overview");

  const customerNav = getNavConfig("customer");
  assert.equal(customerNav.bottomTabs.some((item) => item.action === "menu"), true);
  assert.equal(customerNav.bottomTabs.some((item) => item.to === "/profile"), true);
  assert.equal(customerNav.drawerLinks.length, 7);

  const vendorNav = getNavConfig("vendor");
  assert.equal(vendorNav.bottomTabs.some((item) => item.action === "menu"), true);
  assert.equal(vendorNav.bottomTabs.some((item) => item.to === "/profile"), true);
  assert.equal(vendorNav.drawerLinks.some((item) => item.id === "settings"), true);

  assert.equal(translate("en", "nav.menu"), "Menu");
  assert.equal(translate("ta", "nav.profile").length > 0, true);
  assert.equal(translate("hi", "footer.tagline").length > 0, true);
});

test("produceImage resolves default and fallback image URLs for every item", () => {
  const resolveUrl = (url) =>
    url.startsWith("/api/") ? `https://veggie.example${url}` : url;

  // Item without custom photo falls back automatically to produce image endpoint
  const defaultPath = buildDefaultProduceImagePath({ product_name: "Onion", category: "vegetable" });
  assert.equal(defaultPath, "/api/produce-image?name=Onion&category=vegetable");
  assert.equal(
    resolveProduceImageUrl({ product_name: "Onion", category: "vegetable" }, resolveUrl),
    "https://veggie.example/api/produce-image?name=Onion&category=vegetable"
  );

  // Explicit vendor uploaded photo still takes priority
  assert.equal(
    resolveProduceImageUrl(
      { product_name: "Onion", image_url: "/api/uploads/my_onion.jpg" },
      resolveUrl
    ),
    "https://veggie.example/api/uploads/my_onion.jpg"
  );

  // Error fallback swaps once to guaranteed SVG variant
  const img = { src: "https://broken.example/img.jpg", dataset: {} };
  handleProduceImageError({ currentTarget: img }, { product_name: "Onion", category: "vegetable" }, resolveUrl);
  assert.equal(img.dataset.fallbackApplied, "1");
  assert.equal(
    img.src,
    "https://veggie.example/api/produce-image?name=Onion&category=vegetable&format=svg"
  );
});

test("mandatory field validation messages exist across English, Tamil, and Hindi", () => {
  const keys = [
    "auth.phoneInvalid",
    "overview.productRequired",
    "overview.sellingPriceRequired",
    "overview.costRequired",
    "products.priceRequired",
    "products.stockRequired",
    "cart.customerNameRequired",
    "cart.phoneRequired",
    "settings.businessNameRequired",
    "settings.openingHoursInvalid",
    "auth.resetOtpUnavailable",
    "overview.weeklyTrendHeading",
    "overview.exportCsv",
    "ui.darkMode",
    "ui.lowDataMode",
    "credits.heading",
    "orders.reorder",
    "voice.quickEntryShort",
  ];
  for (const key of keys) {
    const en = translate("en", key);
    const ta = translate("ta", key);
    const hi = translate("hi", key);
    assert.ok(en && en !== key, `Missing English translation for ${key}`);
    assert.ok(ta && ta !== key && ta !== en, `Missing Tamil translation for ${key}`);
    assert.ok(hi && hi !== key && hi !== en, `Missing Hindi translation for ${key}`);
  }
  assert.match(translate("en", "auth.passwordTooShort"), /8/);
});
