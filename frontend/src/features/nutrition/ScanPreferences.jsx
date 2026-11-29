import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import { SCAN_PREFERENCE_GROUPS, togglePreference } from "./healthPreferences.js";

export default function ScanPreferences({ preferences, onChange, onSave, signedIn, saving, notice, noticeKind, busy }) {
  const count = SCAN_PREFERENCE_GROUPS.reduce((total, { key, options }) =>
    total + options.filter(({ value }) => preferences[key]?.includes(value)).length, 0);
  return (
    <details className="card label-preferences">
      <summary>
        <span className="label-result-icon"><Icon name="profile" size={19} /></span>
        <span>
          <strong>Personalize your analysis</strong>
          <span className="small muted">Health conditions, allergies and dietary preferences</span>
        </span>
        <span className="small muted">{count ? `${count} selected` : "Optional"}</span>
      </summary>
      <div className="stack label-preference-fields">
        {SCAN_PREFERENCE_GROUPS.map(({ key, title, options }) => (
          <fieldset key={key} disabled={busy || saving}>
            <legend className="small strong">{title}</legend>
            <div className="label-chip-options">
              {options.map(({ value, label }) => {
                const selected = preferences[key]?.includes(value) ?? false;
                return (
                  <button className="label-pref-chip" type="button" key={value} aria-pressed={selected}
                    onClick={() => onChange({ [key]: togglePreference(preferences[key] ?? [], value) })}>
                    {label}
                  </button>
                );
              })}
            </div>
          </fieldset>
        ))}
        <div className="label-result-actions">
          <Button variant="ghost" size="sm" disabled={!count || busy || saving}
            onClick={() => onChange(Object.fromEntries(SCAN_PREFERENCE_GROUPS.map(({ key, options }) =>
              [key, (preferences[key] ?? []).filter((value) => !options.some((option) => option.value === value))])))}>
            Clear all
          </Button>
          {signedIn && <Button variant="outline" size="sm" onClick={onSave} disabled={busy || saving}>
            {saving ? "Saving…" : "Save to profile"}
          </Button>}
        </div>
        {notice && <p role={noticeKind === "error" ? "alert" : "status"} className="small muted">{notice}</p>}
      </div>
    </details>
  );
}
