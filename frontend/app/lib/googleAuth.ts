import { initializeApp, getApps, getApp } from "firebase/app";
import {
  getAuth,
  GoogleAuthProvider,
  signInWithPopup,
  signOut,
} from "firebase/auth";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api";

const FIREBASE_CONFIG = {
  apiKey: "AIzaSyBeuGZ5D0JiZcMNeloYfwxYdMZHVujIj08",
  authDomain: "geminihackathon-498909.firebaseapp.com",
  projectId: "geminihackathon-498909",
};

function getFirebaseAuth() {
  const app = getApps().length > 0 ? getApp() : initializeApp(FIREBASE_CONFIG);
  return getAuth(app);
}

export interface UserProfile {
  name: string;
  email: string;
  avatarUrl?: string;
  loginProvider: "google" | "guest";
  loginTime: string;
  workspace_id: string;
  role?: string;
  is_admin?: boolean;
  login_count?: number;
  firestore_synced?: boolean;
  session_token?: string;
}

const STORAGE_PROFILE_KEY = "spatial_os_user_profile";
const STORAGE_SESSION_TOKEN_KEY = "spatial_os_session_token";
const STORAGE_USAGE_COUNT_KEY = "spatial_os_app_usage_count_v1";
const STORAGE_PAYMENT_PROMPT_SHOWN_KEY = "spatial_os_payment_prompt_shown_v1";

export const PAYMENT_PROMPT_USAGE_THRESHOLD = 10;

export function getSavedSessionToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    const token = localStorage.getItem(STORAGE_SESSION_TOKEN_KEY);
    if (token) return token;
    const raw = localStorage.getItem(STORAGE_PROFILE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as UserProfile;
      return parsed?.session_token || null;
    }
    return null;
  } catch {
    return null;
  }
}

export function setSavedSessionToken(token: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (token) {
      localStorage.setItem(STORAGE_SESSION_TOKEN_KEY, token);
    } else {
      localStorage.removeItem(STORAGE_SESSION_TOKEN_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

export function getAppUsageCount(): number {
  if (typeof window === "undefined") return 0;
  try {
    const raw = localStorage.getItem(STORAGE_USAGE_COUNT_KEY);
    const parsed = raw ? parseInt(raw, 10) : 0;
    return Number.isFinite(parsed) && parsed >= 0 ? parsed : 0;
  } catch {
    return 0;
  }
}

export function incrementAppUsageCount(): number {
  const next = getAppUsageCount() + 1;
  if (typeof window !== "undefined") {
    try {
      localStorage.setItem(STORAGE_USAGE_COUNT_KEY, String(next));
    } catch {
      // ignore storage errors
    }
  }
  return next;
}

export function hasAutoShownPaymentModal(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return localStorage.getItem(STORAGE_PAYMENT_PROMPT_SHOWN_KEY) === "true";
  } catch {
    return false;
  }
}

export function markAutoShownPaymentModal(): void {
  if (typeof window === "undefined") return;
  try {
    localStorage.setItem(STORAGE_PAYMENT_PROMPT_SHOWN_KEY, "true");
  } catch {
    // ignore storage errors
  }
}

export function getSavedUserProfile(): UserProfile | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(STORAGE_PROFILE_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as UserProfile;
  } catch {
    return null;
  }
}

export function clearSavedUserProfile(): void {
  if (typeof window === "undefined") return;
  localStorage.removeItem(STORAGE_PROFILE_KEY);
  localStorage.removeItem(STORAGE_SESSION_TOKEN_KEY);
  try {
    const auth = getFirebaseAuth();
    signOut(auth).catch(() => {});
  } catch (signOutErr) {
    void signOutErr;
  }
}

export async function verifyGoogleProfileWithBackend(payload: {
  email?: string;
  name?: string;
  avatarUrl?: string;
  idToken?: string;
  accessToken?: string;
}): Promise<UserProfile> {
  const res = await fetch(`${API_BASE_URL}/auth/google/verify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok || !data.profile) {
    throw new Error(data.detail || "Google OAuth verification failed.");
  }
  const sessionToken: string | undefined =
    data.session_token || data.profile?.session_token;
  const profile: UserProfile = {
    ...(data.profile as UserProfile),
    ...(sessionToken ? { session_token: sessionToken } : {}),
  };
  if (typeof window !== "undefined") {
    localStorage.setItem(STORAGE_PROFILE_KEY, JSON.stringify(profile));
    if (sessionToken) {
      setSavedSessionToken(sessionToken);
    }
  }
  return profile;
}

export async function triggerGoogleOAuthLogin(
  onSuccess: (profile: UserProfile) => void,
  onError?: (err: Error) => void
): Promise<void> {
  try {
    const auth = getFirebaseAuth();
    const provider = new GoogleAuthProvider();
    provider.addScope("email");
    provider.addScope("profile");
    provider.setCustomParameters({ prompt: "select_account" });

    const result = await signInWithPopup(auth, provider);
    const credential = GoogleAuthProvider.credentialFromResult(result);
    const user = result.user;

    if (!user.email) {
      throw new Error("Google account did not return an email address.");
    }

    const verified = await verifyGoogleProfileWithBackend({
      email: user.email,
      name: user.displayName || user.email.split("@")[0],
      avatarUrl: user.photoURL || undefined,
      idToken: credential?.idToken || undefined,
      accessToken: credential?.accessToken || undefined,
    });
    onSuccess(verified);
  } catch (err: unknown) {
    const firebaseCode =
      typeof err === "object" && err !== null && "code" in err
        ? String((err as { code?: unknown }).code)
        : undefined;
    if (firebaseCode === "auth/popup-closed-by-user") {
      return;
    }
    onError?.(
      err instanceof Error ? err : new Error(String(err) || "Google Sign-In failed.")
    );
  }
}
