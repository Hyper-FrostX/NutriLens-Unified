import { createPortal } from "react-dom";
import Icon from "../ui/Icon";

/** Sections that also get a slot in the mobile bottom bar (FSSAI stays in the drawer). */
const TAB_IDS = new Set(["analyzer", "history", "knowledge", "preferences"]);

const SECTIONS = [
  { id: "analyzer", label: "Label Analyzer", short: "Analyzer", icon: "scan" },
  { id: "history", label: "History", icon: "history" },
  { id: "knowledge", label: "Knowledge Base", short: "Knowledge", icon: "book" },
  { id: "fssai", label: "FSSAI Guide", icon: "shield" },
  { id: "preferences", label: "Preferences", icon: "settings" },
];

export default function LabelNavigation({ slots, active, onboarding, onNavigate, account }) {
  const links = SECTIONS.map(({ id, label, icon }) => (
    <button
      key={id}
      type="button"
      className="navlink"
      aria-current={id === active ? "page" : undefined}
      onClick={() => {
        onNavigate(id);
        slots.closeDrawer();
      }}
    >
      <Icon name={icon} size={19} />
      <span>{label}</span>
    </button>
  ));

  const tabs = SECTIONS.filter(({ id }) => TAB_IDS.has(id)).map(({ id, label, short, icon }) => (
    <button
      key={id}
      type="button"
      className="tab"
      aria-current={id === active ? "page" : undefined}
      onClick={() => onNavigate(id)}
    >
      <Icon name={icon} size={22} />
      <span>{short ?? label}</span>
    </button>
  ));

  return (
    <>
      {createPortal(account, slots.account)}
      {!onboarding && createPortal(tabs, slots.tabs)}
      {!onboarding && createPortal(links, slots.sidebar)}
    </>
  );
}
