/* Entry point. Mounts the shell once, registers the routes, boots the session.
 *
 * Pages are loaded with dynamic `import()` so the first paint only costs the
 * shell plus the landing page. There is no bundler, so this is a real network
 * win rather than a bookkeeping exercise: ten page modules would otherwise be
 * ten blocking requests before anything renders.
 */

import { el, mount } from "./dom.js";
import { route, fallback, start } from "./router.js";
import { a11yLayer, sidebar, tabbar, topbar, bindDrawer } from "./components/shell.js";
import { applyTheme, bootSession, ensureHealth, restoreMeal } from "./store.js";
import { toastWarn } from "./toast.js";
import { tooltips } from "./tooltip.js";

export function startFoodApp({ mountLabel } = {}) {
  /* ------------------------------------------------------------------- Shell */

  applyTheme();
  tooltips();

  const app = document.getElementById("app");
  if (!app) throw new Error("[app] missing #app mount point");

  const outlet = el("main", { class: "main", id: "main", role: "main", tabindex: "-1" });

  const food = mountLabel ? el("div") : outlet;
  const label = mountLabel ? el("div", { class: "label-app", "data-label-ui": "" }) : null;
  const slots = mountLabel ? {
    account: el("div", { id: "label-account", "data-label-ui": "" }),
    sidebar: el("nav", { class: "sidebar__nav label-nav", "aria-label": "Label Scanning", "data-label-ui": "" }),
    tabs: el("nav", { class: "tabbar", "aria-label": "Label Scanning sections", "data-label-ui": "" }),
  } : null;

  if (slots) {
    app.dataset.module = "food";
    outlet.append(food, label);
  }
  const navigation = sidebar(slots);
  const header = topbar(slots);
  mount(app, ...a11yLayer(), navigation, header, outlet, tabbar(slots), slots ? slots.tabs : null);
  if (slots) slots.closeDrawer = bindDrawer(app, navigation, header, outlet);

  let labelMounted = false;
  function setModule(name) {
    const changed = app.dataset.module !== name;
    app.dataset.module = name;
    food.hidden = name === "label";
    for (const link of app.querySelectorAll("[data-module-target]")) {
      if (link.dataset.moduleTarget === name) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    if (!changed) return;
    window.scrollTo({ top: 0, behavior: "auto" });
    outlet.focus({ preventScroll: true });
    if (name === "label" && !labelMounted) {
      labelMounted = true;
      mountLabel(label, slots).catch((error) => {
        labelMounted = false;
        label.replaceChildren(loadFailure(error));
      });
    }
  }

  /* ------------------------------------------------------------------ Routes */

  /** Wrap a page module in a dynamic import.
   *
   *  This awaits the import but *not* the page's data — pages return their node
   *  immediately and fill in their own skeletons. That ordering matters: the
   *  router moves focus to the new view's heading as soon as the loader resolves
   *  (router.js:96), so a page that resolved only after its fetch would leave
   *  keyboard focus stranded on the old view for the duration of the request.
   */
  const lazy = (importer) => async (context) => {
    try {
      const module = await importer();
      if (typeof module.default !== "function") {
        throw new TypeError("Page module must export a default function");
      }
      return await module.default(context);
    } catch (error) {
      console.error("[app] page failed to load", error);
      return loadFailure(error);
    }
  };

  function loadFailure(error) {
    return el(
      "div",
      { class: "page" },
      el(
        "div",
        { class: "empty" },
        el("h1", { text: "This page didn't load" }),
        el("p", { class: "muted", text: error?.message || "Something went wrong on the way here." }),
        el("button", { class: "btn btn--primary", text: "Reload", onclick: () => location.reload() })
      )
    );
  }

  route("/", lazy(() => import("./pages/home.js")));
  route("/analyzing", lazy(() => import("./pages/analyzing.js")));
  route("/review", lazy(() => import("./pages/review.js")));
  route("/results", lazy(() => import("./pages/results.js")));
  route("/meal/:id", lazy(() => import("./pages/results.js")));
  route("/today", lazy(() => import("./pages/today.js")));
  route("/history", lazy(() => import("./pages/history.js")));
  route("/method", lazy(() => import("./pages/method.js")));
  route("/settings", lazy(() => import("./pages/settings.js")));
  route("/auth", lazy(() => import("./pages/auth.js")));
  fallback(lazy(() => import("./pages/notfound.js")));

  /* -------------------------------------------------------------------- Boot */

  /* The session must resolve before the first page renders, or a guest lands on
   * Today and sees an auth error instead of an empty state. Health is
   * fire-and-forget: it only drives the engine badge in the top bar. */

  restoreMeal();

  ensureHealth()
    .then((health) => {
      if (health?.status && health.status !== "ok") {
        toastWarn("The analysis models are still starting up — an upload may fail for a moment.", {
          title: "Warming up",
        });
      }
    })
    .catch(() => {
      /* Badge stays hidden. Every real action reports its own failure. */
    });

  bootSession()
    .catch(() => null)
    .finally(() => {
      document.documentElement.dataset.booted = "true";
      start(food, mountLabel ? setModule : null);
    });

  window.addEventListener("unhandledrejection", (event) => {
    if (event.reason?.name === "AbortError") return;
    console.error("[app] unhandled rejection", event.reason);
  });
}

if (!document.querySelector("#app[data-unified]")) startFoodApp();
