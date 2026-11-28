import Button from "./ui/Button";
import Icon from "./ui/Icon";

export default function FoodScanPlaceholder({ onSwitchToLabelScanning }) {
  return (
    <div className="page--narrow stack stack--lg anim-rise" style={{ marginInline: "auto" }}>
      <div className="empty card card--pad-lg">
        <div className="empty__icon" style={{ color: "var(--brand)", borderColor: "var(--brand-line)", background: "var(--brand-soft)" }}>
          <Icon name="camera" size={28} />
        </div>
        <span className="chip chip--brand">Unified Shell Integration Slot</span>
        <h1 className="empty__title" style={{ fontSize: "var(--step-2)" }}>
          Food Scan (NutriAI Module)
        </h1>
        <p className="empty__text">
          This top-level navigation slot is reserved for NutriAI&apos;s meal and dish photo
          recognition module in the combined application. LabelLens remains focused on packaged-food
          label scanning and analysis.
        </p>
        <Button type="button" variant="primary" size="lg" onClick={onSwitchToLabelScanning}>
          <Icon name="scan" size={18} />
          <span>Go to Label Scanning</span>
        </Button>
      </div>
    </div>
  );
}
