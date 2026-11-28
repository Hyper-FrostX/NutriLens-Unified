import { createPortal } from "react-dom";
import Icon from "../ui/Icon";

const SECTIONS = [
  { id: "analyzer", label: "Label Analyzer", short: "Scan", icon: "scan" },
  { id: "history", label: "History", icon: "history" },
  { id: "ingredients", label: "Additives", icon: "ingredients" },
  { id: "knowledge", label: "Knowledge Base", short: "Knowledge", icon: "book" },
  { id: "fssai", label: "FSSAI Guide", short: "FSSAI", icon: "shield" },
  { id: "preferences", label: "Preferences", short: "Prefs", icon: "settings" },
];

export default function LabelNavigation({ slots, active, onboarding, onNavigate, account }) {
  function links(mobile) {
    return SECTIONS.map(({ id, label, short, icon }) => (
      <button
        key={id}
        type="button"
        className={mobile ? "tab" : "navlink"}
        aria-current={id === active ? "page" : undefined}
        onClick={() => onNavigate(id)}
      >
        <Icon name={icon} size={mobile ? 21 : 19} />
        <span>{mobile ? short || label : label}</span>
      </button>
    ));
  }

  return (
    <>
      {createPortal(account, slots.account)}
      {!onboarding && createPortal(links(false), slots.sidebar)}
      {!onboarding && createPortal(links(true), slots.mobile)}
    </>
  );
}
