import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";
import HealthPreferencePicker from "./HealthPreferencePicker";

export default function HealthOnboarding({
  healthConditions,
  allergens,
  onHealthConditionsChange,
  onAllergensChange,
  onContinue,
  onSkip,
  requiresSignIn,
  error,
  isSaving,
  editingMode = false,
  onSave,
  onBack,
  notice,
  noticeKind = "success",
}) {
  return (
    <div className="page--narrow stack stack--lg anim-rise" style={{ marginInline: "auto" }}>
      <div className="hero">
        <p className="eyebrow">
          {editingMode ? "Your personal profile" : "Personalize your label review"}
        </p>
        <h1 className="hero__title">
          {editingMode
            ? "Manage your health preferences"
            : "Let's understand your health needs"}
        </h1>
        <p className="hero__lede">
          {editingMode
            ? "Update the health conditions and allergies you want included in your label analysis."
            : "Select any health conditions that are relevant to you. This helps LabelLens identify ingredients and nutrients that may need your attention."}
        </p>
      </div>

      {!editingMode && requiresSignIn && (
        <div className="panel panel--info stack stack--xs" role="status">
          <strong className="small">Sign in to save and use these preferences</strong>
          <p className="small muted">
            Health and allergy selections are sensitive information. They are saved securely to
            your account, not to this browser.
          </p>
          {error && (
            <p className="small" style={{ color: "var(--danger)" }} role="alert">
              {error}
            </p>
          )}
        </div>
      )}

      <HealthPreferencePicker
        healthConditions={healthConditions}
        allergens={allergens}
        onHealthConditionsChange={onHealthConditionsChange}
        onAllergensChange={onAllergensChange}
      />

      {notice && (
        <div
          className={`panel ${noticeKind === "error" ? "panel--danger" : ""}`}
          role={noticeKind === "error" ? "alert" : "status"}
        >
          <p className="small">{notice}</p>
        </div>
      )}

      {editingMode ? (
        <div className="stack stack--sm">
          <div className="row">
            <Button type="button" variant="primary" size="lg" disabled={isSaving} onClick={onSave}>
              {isSaving ? (
                <>
                  <Spinner />
                  <span>Saving preferences…</span>
                </>
              ) : (
                <span>Save Preferences</span>
              )}
            </Button>
            <Button type="button" variant="outline" size="lg" disabled={isSaving} onClick={onBack}>
              <Icon name="arrowLeft" size={16} />
              <span>Back to Label Analyzer</span>
            </Button>
          </div>
          {!requiresSignIn && (
            <p className="small muted">
              You are not signed in. Changes apply to this session and are not saved to an account.
            </p>
          )}
        </div>
      ) : (
        <div className="stack stack--sm">
          <div className="row">
            <Button
              type="button"
              variant="primary"
              size="lg"
              disabled={isSaving}
              onClick={onContinue}
            >
              {isSaving ? (
                <>
                  <Spinner />
                  <span>Saving preferences…</span>
                </>
              ) : (
                <span>Continue to Label Analyzer</span>
              )}
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="lg"
              disabled={isSaving}
              onClick={onSkip}
            >
              Skip for now
            </Button>
          </div>
          {requiresSignIn && (
            <p className="small muted">
              You can also skip and use Label Analyzer without saving personal preferences.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
