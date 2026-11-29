import Icon from "../../components/ui/Icon";
import {
  ALLERGEN_OPTIONS,
  HEALTH_CONDITION_OPTIONS,
  togglePreference,
} from "../nutrition/healthPreferences.js";

function ChoiceCards({ options, selectedValues, onChange }) {
  return (
    <div className="preference-grid">
      {options.map((option) => {
        const selected = selectedValues.includes(option.value);
        return (
          <label
            className={`preference-card ${selected ? "selected" : ""}`}
            key={option.value}
          >
            <input
              type="checkbox"
              checked={selected}
              onChange={() => onChange(togglePreference(selectedValues, option.value))}
            />
            <span className="preference-card__icon" aria-hidden="true">
              <Icon name={option.icon} size={16} />
            </span>
            <span className="stack stack--xs" style={{ gap: "4px" }}>
              <strong className="small">{option.label}</strong>
              {option.detail && <span className="xsmall muted">{option.detail}</span>}
            </span>
            <span className="preference-card__check" aria-hidden="true">
              {selected ? <Icon name="check" size={16} /> : null}
            </span>
          </label>
        );
      })}
    </div>
  );
}

export default function HealthPreferencePicker({
  healthConditions,
  allergens,
  onHealthConditionsChange,
  onAllergensChange,
  compact = false,
}) {
  return (
    <div className={`stack ${compact ? "stack--sm" : "stack--md"}`}>
      <section className="card card--pad-lg stack stack--sm" aria-labelledby="health-preferences-title">
        <div className="stack stack--xs">
          <h2 id="health-preferences-title" className="card__title" style={{ fontSize: "var(--step-1)" }}>
            Health conditions
          </h2>
          <p className="small muted">
            Select any health conditions that are relevant to you. This helps LabelLens identify
            ingredients and nutrients that may need your attention.
          </p>
        </div>
        <ChoiceCards
          options={HEALTH_CONDITION_OPTIONS}
          selectedValues={healthConditions}
          onChange={onHealthConditionsChange}
        />
      </section>

      <section className="card card--pad-lg stack stack--sm" aria-labelledby="allergy-preferences-title">
        <div className="stack stack--xs">
          <h2 id="allergy-preferences-title" className="card__title" style={{ fontSize: "var(--step-1)" }}>
            Do you have any food allergies?
          </h2>
          <p className="small muted">
            Select the ingredients you are allergic to. LabelLens will highlight relevant allergens
            when analyzing food labels.
          </p>
        </div>
        <ChoiceCards
          options={ALLERGEN_OPTIONS}
          selectedValues={allergens}
          onChange={onAllergensChange}
        />
      </section>
    </div>
  );
}
