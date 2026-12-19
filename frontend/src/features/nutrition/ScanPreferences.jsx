import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import { SCAN_PREFERENCE_GROUPS, togglePreference } from "./healthPreferences.js";

export default function ScanPreferences({
  preferences, onChange, onSave, signedIn, saving, notice, noticeKind, busy, applying, onApply, changed, applyError, report = false,
}) {
  const count = SCAN_PREFERENCE_GROUPS.reduce((total, { key, options }) =>
    total + options.filter(({ value }) => preferences[key]?.includes(value)).length, 0);
  return (
    <details className={report ? "label-preferences lr-preferences" : "card label-preferences"} aria-busy={Boolean(applying)}>
      <summary>
        <span className="label-result-icon"><Icon name={report ? "settings" : "profile"} size={19} /></span>
        <span>
          <strong>{report ? count ? "Edit preferences" : "Personalize results" : "Personalize your analysis"}</strong>
          {!report && <span className="small muted">Health conditions, allergies, dietary preferences and nutrition goals</span>}
        </span>
        {!report && <span className="small muted">{applying ? "Updating…" : count ? `${count} selected` : "Optional"}</span>}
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
            onClick={() => onChange(Object.fromEntries(SCAN_PREFERENCE_GROUPS.map(({ key }) =>
              [key, []])))}>
            Clear all
          </Button>
          {signedIn && <Button variant="outline" size="sm" onClick={onSave} disabled={busy || saving || applying}>
            {saving ? "Saving…" : "Save to profile"}
          </Button>}
        </div>
        {onApply && changed && !applying && <div className="stack stack--xs">
          <Button variant="primary" size="sm" disabled={busy || saving} onClick={() => onApply(preferences)}>
            Update report
          </Button>
        </div>}
        {applying && <p className="small muted" role="status">Updating report…</p>}
        {onApply && applyError && <p className="small label-edit-error" role="alert">{applyError}</p>}
        {notice && <p role={noticeKind === "error" ? "alert" : "status"} className="small muted">{notice}</p>}
      </div>
    </details>
  );
}
