import BrandLogo from "../ui/BrandLogo";
import Icon from "../ui/Icon";
import UnifiedModeSwitcher from "../navigation/UnifiedModeSwitcher";

const NAV_ITEMS = [
  { id: "analyzer", label: "Label Analyzer", shortLabel: "Scan", icon: "scan", tab: true },
  { id: "ingredients", label: "Ingredients", shortLabel: "Additives", icon: "ingredients", tab: true },
  { id: "history", label: "Scan History", shortLabel: "History", icon: "history", tab: true },
  { id: "knowledge", label: "Knowledge Base", shortLabel: "Catalog", icon: "book", tab: false },
  { id: "fssai", label: "FSSAI Guide", shortLabel: "FSSAI", icon: "shield", tab: false },
  { id: "preferences", label: "Preferences", shortLabel: "Prefs", icon: "settings", tab: true },
];

export default function AppShell({
  activeMode = "label-scanning",
  onModeChange = () => {},
  activeSection = "analyzer",
  onNavigate = () => {},
  headerAction = null,
  onboarding = false,
  theme = "dark",
  onToggleTheme = () => {},
  children,
}) {
  const showSidebar = !onboarding && activeMode === "label-scanning";
  const currentEntry = NAV_ITEMS.find((item) => item.id === activeSection);

  return (
    <div className={`app ${showSidebar ? "" : "app--no-sidebar"}`}>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>

      {showSidebar && (
        <aside className="sidebar" aria-label="Label Scanning navigation">
          <a
            href="/"
            className="sidebar__brand"
            aria-label="LabelLens home"
            onClick={(event) => {
              event.preventDefault();
              onNavigate("analyzer");
            }}
          >
            <BrandLogo size={28} />
            <span>LabelLens</span>
          </a>

          <nav className="sidebar__nav" aria-label="Main">
            {NAV_ITEMS.map((item) => (
              <button
                key={item.id}
                type="button"
                className="navlink"
                aria-current={activeSection === item.id ? "page" : undefined}
                onClick={() => onNavigate(item.id)}
              >
                <Icon name={item.icon} size={19} />
                <span>{item.label}</span>
              </button>
            ))}
          </nav>

          <div className="sidebar__foot">
            <button
              type="button"
              className="navlink"
              aria-label={`Switch to ${theme === "light" ? "dark" : "light"} theme`}
              onClick={onToggleTheme}
            >
              <Icon name={theme === "light" ? "moon" : "sun"} size={19} />
              <span>{theme === "light" ? "Dark theme" : "Light theme"}</span>
            </button>
          </div>
        </aside>
      )}

      <header className="topbar">
        <a
          className="topbar__brand"
          href="/"
          aria-label="LabelLens home"
          onClick={(event) => {
            event.preventDefault();
            onModeChange("label-scanning");
            onNavigate("analyzer");
          }}
        >
          <BrandLogo size={26} />
          <span>LabelLens</span>
        </a>

        {!onboarding && activeMode === "label-scanning" && currentEntry && currentEntry.id !== "analyzer" && (
          <div className="topbar__title strong hide-sm">{currentEntry.label}</div>
        )}

        <div className="topbar__mode">
          <UnifiedModeSwitcher activeMode={activeMode} onModeChange={onModeChange} />
        </div>

        <div className="topbar__actions">
          <span
            className="chip chip--dot chip--brand hide-sm"
            title="Rule-based nutrition & OCR analysis engine ready"
          >
            <span>OCR + Rules</span>
          </span>
          <button
            type="button"
            className="btn btn--ghost btn--icon"
            aria-label={`Switch to ${theme === "light" ? "dark" : "light"} theme`}
            title={theme === "light" ? "Dark theme" : "Light theme"}
            onClick={onToggleTheme}
          >
            <Icon name={theme === "light" ? "moon" : "sun"} size={18} />
          </button>
          {headerAction}
        </div>
      </header>

      <main className="main" id="main-content" tabIndex={-1}>
        <div className="page">{children}</div>
      </main>

      {showSidebar && (
        <nav className="tabbar" aria-label="Mobile navigation">
          {NAV_ITEMS.filter((item) => item.tab).map((item) => (
            <button
              key={item.id}
              type="button"
              className="tab"
              aria-current={activeSection === item.id ? "page" : undefined}
              onClick={() => onNavigate(item.id)}
            >
              <Icon name={item.icon} size={22} />
              <span>{item.shortLabel}</span>
            </button>
          ))}
        </nav>
      )}
    </div>
  );
}
