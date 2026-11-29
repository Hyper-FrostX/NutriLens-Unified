import { createPortal } from "react-dom";
import Icon from "../ui/Icon";

const SECTIONS = [
  { id: "analyzer", label: "Label Analyzer", icon: "scan" },
  { id: "history", label: "History", icon: "history" },
  { id: "knowledge", label: "Knowledge Base", icon: "book" },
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

  return (
    <>
      {createPortal(account, slots.account)}
      {!onboarding && createPortal(links, slots.sidebar)}
    </>
  );
}
