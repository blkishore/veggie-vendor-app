export function fallbackBackPath(pathname = "/", role = null) {
  if (pathname.startsWith("/customer/bill")) return "/customer/main";
  if (pathname.startsWith("/customer/payment")) return "/customer/cart";
  if (pathname.startsWith("/customer/cart")) return "/customer/main";
  if (pathname.startsWith("/customer")) return "/";
  if (pathname.startsWith("/vendor/") && pathname !== "/vendor/overview") {
    return "/vendor/overview";
  }
  if (pathname.startsWith("/vendor")) return "/";
  if (pathname === "/profile" || pathname === "/account" || pathname === "/support") {
    if (role === "vendor") return "/vendor/overview";
    if (role === "customer") return "/customer/main";
  }
  return "/";
}

const isAccountPath = (p) => p === "/profile" || p === "/account";

export function getNavConfig(role = null) {
  if (role === "vendor") {
    return {
      desktopLinks: [
        { id: "home", to: "/", icon: "🏠", labelKey: "nav.home", match: (p) => p === "/" },
        { id: "overview", to: "/vendor/overview", icon: "📊", labelKey: "nav.overview", match: (p) => p === "/vendor/overview" },
        { id: "orders", to: "/vendor/orders", icon: "📦", labelKey: "nav.orders", match: (p) => p === "/vendor/orders" },
        { id: "products", to: "/vendor/products", icon: "🥕", labelKey: "nav.products", match: (p) => p === "/vendor/products" },
        { id: "profile", to: "/profile", icon: "👤", labelKey: "nav.profile", match: isAccountPath },
        { id: "support", to: "/vendor/support", icon: "💬", labelKey: "support.navShort", match: (p) => p === "/vendor/support" || p === "/support" },
      ],
      bottomTabs: [
        { id: "overview", to: "/vendor/overview", icon: "📊", labelKey: "nav.overview", match: (p) => p === "/vendor/overview" },
        { id: "orders", to: "/vendor/orders", icon: "📦", labelKey: "nav.orders", match: (p) => p === "/vendor/orders" },
        { id: "products", to: "/vendor/products", icon: "🥕", labelKey: "nav.products", match: (p) => p === "/vendor/products" },
        { id: "profile", to: "/profile", icon: "👤", labelKey: "nav.profile", match: isAccountPath },
        { id: "menu", action: "menu", icon: "☰", labelKey: "nav.menu", match: () => false },
      ],
      drawerLinks: [
        { id: "home", to: "/", icon: "🏠", labelKey: "nav.home", match: (p) => p === "/" },
        { id: "overview", to: "/vendor/overview", icon: "📊", labelKey: "nav.overview", match: (p) => p === "/vendor/overview" },
        { id: "orders", to: "/vendor/orders", icon: "📦", labelKey: "nav.orders", match: (p) => p === "/vendor/orders" },
        { id: "products", to: "/vendor/products", icon: "🥕", labelKey: "nav.products", match: (p) => p === "/vendor/products" },
        { id: "gallery", to: "/vendor/gallery", icon: "🖼️", labelKey: "nav.gallery", match: (p) => p === "/vendor/gallery" },
        { id: "settings", to: "/vendor/settings", icon: "⚙️", labelKey: "nav.settings", match: (p) => p === "/vendor/settings" },
        { id: "profile", to: "/profile", icon: "👤", labelKey: "nav.profile", match: isAccountPath },
        { id: "support", to: "/vendor/support", icon: "💬", labelKey: "nav.support", match: (p) => p === "/vendor/support" || p === "/support" },
      ],
    };
  }

  if (role === "customer") {
    return {
      desktopLinks: [
        { id: "home", to: "/", icon: "🏠", labelKey: "nav.home", match: (p) => p === "/" },
        { id: "shop", to: "/customer/main", icon: "🛍️", labelKey: "nav.shop", match: (p) => p === "/customer/main" },
        { id: "cart", to: "/customer/cart", icon: "🧺", labelKey: "nav.cart", match: (p) => p === "/customer/cart" || p.startsWith("/customer/payment") || p.startsWith("/customer/bill") },
        { id: "profile", to: "/profile", icon: "👤", labelKey: "nav.profile", match: isAccountPath },
        { id: "support", to: "/support", icon: "💬", labelKey: "support.navShort", match: (p) => p === "/support" },
      ],
      bottomTabs: [
        { id: "shop", to: "/customer/main", icon: "🛍️", labelKey: "nav.shop", match: (p) => p === "/customer/main" },
        { id: "cart", to: "/customer/cart", icon: "🧺", labelKey: "nav.cart", match: (p) => p === "/customer/cart" || p.startsWith("/customer/payment") || p.startsWith("/customer/bill") },
        { id: "support", to: "/support", icon: "💬", labelKey: "support.navShort", match: (p) => p === "/support" },
        { id: "profile", to: "/profile", icon: "👤", labelKey: "nav.profile", match: isAccountPath },
        { id: "menu", action: "menu", icon: "☰", labelKey: "nav.menu", match: () => false },
      ],
      drawerLinks: [
        { id: "home", to: "/", icon: "🏠", labelKey: "nav.home", match: (p) => p === "/" },
        { id: "shop", to: "/customer/main", icon: "🛍️", labelKey: "nav.shop", match: (p) => p === "/customer/main" },
        { id: "cart", to: "/customer/cart", icon: "🧺", labelKey: "nav.cart", match: (p) => p === "/customer/cart" },
        { id: "payment", to: "/customer/payment", icon: "💳", labelKey: "flow.stepPayment", match: (p) => p === "/customer/payment" },
        { id: "bill", to: "/customer/bill", icon: "🧾", labelKey: "flow.stepBill", match: (p) => p === "/customer/bill" },
        { id: "profile", to: "/profile", icon: "👤", labelKey: "nav.profile", match: isAccountPath },
        { id: "support", to: "/support", icon: "💬", labelKey: "nav.support", match: (p) => p === "/support" },
      ],
    };
  }

  return {
    desktopLinks: [
      { id: "home", to: "/", icon: "🏠", labelKey: "nav.home", match: (p) => p === "/" },
      { id: "support", to: "/support", icon: "💬", labelKey: "support.navShort", match: (p) => p === "/support" },
    ],
    bottomTabs: [
      { id: "home", to: "/", icon: "🏠", labelKey: "nav.home", match: (p) => p === "/" },
      { id: "support", to: "/support", icon: "💬", labelKey: "support.navShort", match: (p) => p === "/support" },
      { id: "profile", action: "profile", icon: "👤", labelKey: "nav.profile", match: () => false },
      { id: "menu", action: "menu", icon: "☰", labelKey: "nav.menu", match: () => false },
    ],
    drawerLinks: [
      { id: "home", to: "/", icon: "🏠", labelKey: "nav.home", match: (p) => p === "/" },
      { id: "support", to: "/support", icon: "💬", labelKey: "nav.support", match: (p) => p === "/support" },
    ],
  };
}
