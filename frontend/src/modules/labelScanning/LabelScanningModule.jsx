import AdditiveScanner from "../../components/AdditiveScanner";
import FssaiGuide from "../../components/FssaiGuide";
import KnowledgeBaseExplorer from "../../components/KnowledgeBaseExplorer";
import Button from "../../components/ui/Button";
import Icon from "../../components/ui/Icon";
import NutritionWorkspace from "../../features/nutrition/NutritionWorkspace";
import ScanHistoryPanel from "../../features/nutrition/ScanHistoryPanel";
import HealthOnboarding from "../../features/onboarding/HealthOnboarding";

/**
 * Reusable Label Scanning module designed to be mounted inside either
 * LabelLens's standalone shell or the future unified NutriAI + LabelLens shell.
 */
export default function LabelScanningModule({
  apiBaseUrl,
  activeSection,
  onNavigate,
  showOnboarding,
  showIngredientExplorer,
  onShowIngredientExplorerChange,
  onboardingStorageWarning,
  preferences,
  onChangeHealthConditions,
  onChangeAllergens,
  onContinueOnboarding,
  onSkipOnboarding,
  onSavePreferencesFromNavigation,
  onExplanationLevelChange,
  requiresSignIn,
  preferencesError,
  isSavingPreferences,
  preferenceNotice,
  preferenceNoticeKind,
  accessToken,
  onAuthExpired,
  onOpenAccount,
}) {
  if (showOnboarding) {
    return (
      <HealthOnboarding
        healthConditions={preferences.healthConditions}
        allergens={preferences.allergens}
        onHealthConditionsChange={onChangeHealthConditions}
        onAllergensChange={onChangeAllergens}
        onContinue={onContinueOnboarding}
        onSkip={onSkipOnboarding}
        requiresSignIn={requiresSignIn}
        error={preferencesError}
        isSaving={isSavingPreferences}
      />
    );
  }

  if (activeSection === "fssai") {
    return (
      <div className="stack">
        {onboardingStorageWarning && (
          <div className="panel panel--warn" role="status">
            <p className="small">{onboardingStorageWarning}</p>
          </div>
        )}
        <FssaiGuide onAnalyze={() => onNavigate("analyzer")} />
      </div>
    );
  }

  if (activeSection === "knowledge") {
    return <KnowledgeBaseExplorer apiBaseUrl={apiBaseUrl} />;
  }

  if (activeSection === "ingredients") {
    return <AdditiveScanner apiBaseUrl={apiBaseUrl} />;
  }

  if (activeSection === "history") {
    return (
      <ScanHistoryPanel
        key={accessToken}
        apiBaseUrl={apiBaseUrl}
        accessToken={accessToken}
        onAuthExpired={onAuthExpired}
        onSignInClick={onOpenAccount}
        onAnalyzeClick={() => onNavigate("analyzer")}
      />
    );
  }

  if (activeSection === "preferences") {
    return (
      <HealthOnboarding
        editingMode
        healthConditions={preferences.healthConditions}
        allergens={preferences.allergens}
        onHealthConditionsChange={onChangeHealthConditions}
        onAllergensChange={onChangeAllergens}
        onSave={onSavePreferencesFromNavigation}
        onBack={() => onNavigate("analyzer")}
        requiresSignIn={Boolean(accessToken)}
        error={preferenceNoticeKind === "error" ? preferenceNotice : ""}
        isSaving={isSavingPreferences}
        notice={preferenceNotice}
        noticeKind={preferenceNoticeKind}
      />
    );
  }

  if (showIngredientExplorer) {
    return (
      <div className="stack">
        {onboardingStorageWarning && (
          <div className="panel panel--warn" role="status">
            <p className="small">{onboardingStorageWarning}</p>
          </div>
        )}
        <div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => onShowIngredientExplorerChange(false)}
          >
            <Icon name="arrowLeft" size={16} />
            <span>Back to Label Analyzer</span>
          </Button>
        </div>
        <AdditiveScanner apiBaseUrl={apiBaseUrl} />
      </div>
    );
  }

  return (
    <div className="stack">
      {onboardingStorageWarning && (
        <div className="panel panel--warn" role="status">
          <p className="small">{onboardingStorageWarning}</p>
        </div>
      )}
      <NutritionWorkspace
        apiBaseUrl={apiBaseUrl}
        accessToken={accessToken}
        healthConditions={preferences.healthConditions}
        allergens={preferences.allergens}
        explanationLevel={preferences.expertiseLevel}
        onExplanationLevelChange={onExplanationLevelChange}
        onShowIngredients={() => onShowIngredientExplorerChange(true)}
        onAuthExpired={onAuthExpired}
      />
    </div>
  );
}
