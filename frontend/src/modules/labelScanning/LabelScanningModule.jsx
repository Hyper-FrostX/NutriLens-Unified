import FssaiGuide from "../../components/FssaiGuide";
import KnowledgeBaseExplorer from "../../components/KnowledgeBaseExplorer";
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
  preferences,
  onChangeScanPreferences,
  onSavePreferencesFromNavigation,
  isSavingPreferences,
  preferenceNotice,
  preferenceNoticeKind,
  accessToken,
  onAuthExpired,
  onOpenAccount,
}) {
  if (activeSection === "fssai") {
    return <FssaiGuide onAnalyze={() => onNavigate("analyzer")} />;
  }

  if (activeSection === "knowledge") {
    return <KnowledgeBaseExplorer apiBaseUrl={apiBaseUrl} />;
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
        onHealthConditionsChange={(healthConditions) => onChangeScanPreferences({ healthConditions })}
        onAllergensChange={(allergens) => onChangeScanPreferences({ allergens })}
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

  return (
    <NutritionWorkspace
      apiBaseUrl={apiBaseUrl}
      accessToken={accessToken}
      preferences={preferences}
      onChangeScanPreferences={onChangeScanPreferences}
      onSavePreferences={onSavePreferencesFromNavigation}
      preferenceNotice={preferenceNotice}
      preferenceNoticeKind={preferenceNoticeKind}
      isSavingPreferences={isSavingPreferences}
      explanationLevel={preferences.expertiseLevel}
      onAuthExpired={onAuthExpired}
    />
  );
}
