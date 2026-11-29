import { useCallback, useEffect, useState } from "react";

import LabelNavigation from "./components/layout/LabelNavigation";
import "./styles/components.css";
import "./styles/labellens.css";
import AccountPanel from "./features/nutrition/AccountPanel";
import { createAuthSession } from "./features/auth/authSession.js";
import { buildHealthProfileUpdate } from "./features/nutrition/healthPreferences.js";
import { LabelScanningModule } from "./modules/labelScanning";

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "/api/label"
).replace(/\/+$/, "");

async function readProfileResponse(response, onAuthExpired) {
  if (response.status === 401) {
    onAuthExpired?.();
    throw new Error("Your session expired. Sign in again.");
  }
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error(
      response.ok
        ? "The backend returned an unreadable profile response."
        : `Profile request failed (HTTP ${response.status}).`
    );
  }
  if (!response.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : null;
    throw new Error(detail ?? `Profile request failed (HTTP ${response.status}).`);
  }
  return data;
}

const emptyPreferences = {
  healthConditions: [], allergens: [], dietaryPreferences: [], nutritionGoals: [], expertiseLevel: "beginner",
};

function fromProfile(profile) {
  return {
    healthConditions: profile.health_conditions ?? [],
    allergens: profile.allergens ?? [],
    dietaryPreferences: profile.dietary_preferences ?? [],
    nutritionGoals: profile.nutrition_goals ?? [],
    expertiseLevel: profile.expertise_level,
    profileLoaded: true,
  };
}

export default function App({ slots }) {
  const [activeSection, setActiveSection] = useState("analyzer");
  const [isSavingPreferences, setIsSavingPreferences] = useState(false);
  const [preferenceNotice, setPreferenceNotice] = useState("");
  const [preferenceNoticeKind, setPreferenceNoticeKind] = useState("success");
  const [preferences, setPreferences] = useState(emptyPreferences);
  const [isAccountOpen, setIsAccountOpen] = useState(false);
  const [authSession, setAuthSession] = useState(null);
  const [sessionExpired, setSessionExpired] = useState(false);


  useEffect(() => {
    if (!authSession) return undefined;
    const remaining = authSession.expiresAt - Date.now();
    const timeout = window.setTimeout(() => {
      setAuthSession(null);
      setSessionExpired(true);
      setPreferences(emptyPreferences);
    }, Math.max(0, remaining));
    return () => window.clearTimeout(timeout);
  }, [authSession]);

  const updateAuthSession = useCallback((accessToken, expiresIn = 1800) => {
    if (typeof accessToken !== "string" || !accessToken) {
      setAuthSession(null);
      setPreferences(emptyPreferences);
      return;
    }
    const session = createAuthSession(accessToken, expiresIn);
    if (!session) {
      setAuthSession(null);
      setSessionExpired(true);
      setPreferences(emptyPreferences);
      return;
    }
    setAuthSession(session);
    setSessionExpired(false);
  }, []);

  const expireAuthSession = useCallback(() => {
    setAuthSession(null);
    setSessionExpired(true);
    setPreferences(emptyPreferences);
  }, []);

  const updatePreferences = useCallback((nextPreferences) => {
    setPreferences((current) => ({ ...current, ...nextPreferences }));
  }, []);

  const onPreferencesLoaded = useCallback((profile) => {
    setPreferences(fromProfile(profile));
  }, []);

  function changeScanPreferences(changes) {
    setPreferenceNotice("");
    updatePreferences(changes);
  }

  async function savePreferencesFromNavigation() {
    setPreferenceNotice("");
    setPreferenceNoticeKind("success");
    if (!authSession?.accessToken) {
      setPreferenceNotice(
        "Preferences updated for this session. Sign in to save them to your account."
      );
      setPreferenceNoticeKind("success");
      return;
    }

    setIsSavingPreferences(true);
    try {
      const headers = { Authorization: `Bearer ${authSession.accessToken}` };
      const currentProfile = await readProfileResponse(
        await fetch(`${API_BASE_URL}/profile`, { headers }),
        expireAuthSession
      );
      const savedProfile = await readProfileResponse(
        await fetch(`${API_BASE_URL}/profile`, {
          method: "PUT",
          headers: {
            ...headers,
            "Content-Type": "application/json",
          },
          body: JSON.stringify(
            buildHealthProfileUpdate(
              currentProfile,
              preferences.healthConditions,
              preferences.allergens,
              preferences
            )
          ),
        }),
        expireAuthSession
      );
      updatePreferences(fromProfile(savedProfile));
      setPreferenceNotice(
        "Preferences saved successfully. Future label analyses will use these selections."
      );
      setPreferenceNoticeKind("success");
    } catch (error) {
      setPreferenceNotice(
        error instanceof TypeError
          ? `Could not connect to the LabelLens API at ${API_BASE_URL}.`
          : error.message
      );
      setPreferenceNoticeKind("error");
    } finally {
      setIsSavingPreferences(false);
    }
  }

  function navigate(section) {
    setPreferenceNotice("");
    setActiveSection(section);
  }

  const accountPanel = (
    <AccountPanel
      key={authSession?.accessToken ? "authenticated" : "guest"}
      apiBaseUrl={API_BASE_URL}
      accessToken={authSession?.accessToken ?? ""}
      onAuthChange={updateAuthSession}
      onAuthExpired={expireAuthSession}
      sessionExpired={sessionExpired}
      isOpen={isAccountOpen}
      onOpenChange={setIsAccountOpen}
      onPreferencesChange={updatePreferences}
      onPreferencesLoaded={onPreferencesLoaded}
    />
  );

  return (
    <div className="page">
      <LabelNavigation
        slots={slots}
        active={activeSection}
        onNavigate={navigate}
        account={accountPanel}
      />
      <LabelScanningModule
        apiBaseUrl={API_BASE_URL}
        activeSection={activeSection}
        onNavigate={navigate}
        preferences={preferences}
        onChangeScanPreferences={changeScanPreferences}
        onSavePreferencesFromNavigation={savePreferencesFromNavigation}
        isSavingPreferences={isSavingPreferences}
        preferenceNotice={preferenceNotice}
        preferenceNoticeKind={preferenceNoticeKind}
        accessToken={authSession?.accessToken ?? ""}
        onAuthExpired={expireAuthSession}
        onOpenAccount={() => setIsAccountOpen(true)}
      />
    </div>
  );
}
