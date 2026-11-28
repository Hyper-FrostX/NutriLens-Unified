import Icon from "../ui/Icon";

export default function UnifiedModeSwitcher({
  activeMode = "label-scanning",
  onModeChange,
}) {
  return (
    <div
      className="segmented"
      role="group"
      aria-label="Primary application mode"
    >
      <button
        type="button"
        className="segmented__btn segmented__btn--brand"
        aria-pressed={activeMode === "food-scan"}
        onClick={() => onModeChange("food-scan")}
      >
        <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
          <Icon name="camera" size={14} />
          <span>Food Scan</span>
        </span>
      </button>
      <button
        type="button"
        className="segmented__btn segmented__btn--brand"
        aria-pressed={activeMode === "label-scanning"}
        onClick={() => onModeChange("label-scanning")}
      >
        <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
          <Icon name="scan" size={14} />
          <span>Label Scanning</span>
        </span>
      </button>
    </div>
  );
}
