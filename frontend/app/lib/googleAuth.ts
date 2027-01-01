import { initializeApp, getApps, getApp } from "firebase/app";
import {
  getAuth,
  GoogleAuthProvider,
  signInWithPopup,
  signInWithRedirect,
  getRedirectResult,
  onAuthStateChanged,
  signOut,
  type User,
} from "firebase/auth";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api";

export const OWNER_ADMIN_EMAIL = (
  process.env.NEXT_PUBLIC_ADMIN_EMAIL || ""
).trim().toLowerCase();

export const FIREBASE_CONFIG = {
  projectId: process.env.NEXT_PUBLIC_FIREBASE_PROJECT_ID || "",
  appId: process.env.NEXT_PUBLIC_FIREBASE_APP_ID || "",
  apiKey: process.env.NEXT_PUBLIC_FIREBASE_API_KEY || "",
  authDomain: process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN || "",
  storageBucket: process.env.NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET || "",
  messagingSenderId: process.env.NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID || "",
};

function getFirebaseAuth() {
  if (!FIREBASE_CONFIG.apiKey || !FIREBASE_CONFIG.projectId) {
    throw new Error("Firebase web authentication is not configured for this environment.");
  }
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
  fetch(`${API_BASE_URL}/auth/logout`, {
    method: "POST",
    credentials: "include",
  }).catch(() => {});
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
  firebaseIdToken?: string;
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

function waitForFirebaseUser(timeoutMs = 2500): Promise<User | null> {
  const auth = getFirebaseAuth();
  if (auth.currentUser) {
    return Promise.resolve(auth.currentUser);
  }
  return new Promise((resolve) => {
    let settled = false;
    const finish = (u: User | null) => {
      if (!settled) {
        settled = true;
        resolve(u);
      }
    };
    const timer = setTimeout(() => {
      unsub();
      finish(auth.currentUser);
    }, timeoutMs);
    const unsub = onAuthStateChanged(auth, (u) => {
      clearTimeout(timer);
      unsub();
      finish(u);
    });
  });
}

export async function refreshBackendSessionFromFirebase(): Promise<UserProfile | null> {
  try {
    const fbUser = await waitForFirebaseUser(2500);
    if (!fbUser) return null;
    const firebaseIdToken = await fbUser.getIdToken(true);
    if (!firebaseIdToken) return null;
    return await verifyGoogleProfileWithBackend({
      firebaseIdToken,
      email: fbUser.email || undefined,
      name: fbUser.displayName || fbUser.email?.split("@")[0] || undefined,
      avatarUrl: fbUser.photoURL || undefined,
    });
  } catch {
    return null;
  }
}

export async function completeGoogleRedirectIfNeeded(): Promise<UserProfile | null> {
  try {
    const auth = getFirebaseAuth();
    const result = await getRedirectResult(auth);
    if (!result || !result.user) return null;
    const firebaseIdToken = await result.user.getIdToken();
    const credential = GoogleAuthProvider.credentialFromResult(result);
    return await verifyGoogleProfileWithBackend({
      firebaseIdToken,
      email: result.user.email || undefined,
      name:
        result.user.displayName ||
        result.user.email?.split("@")[0] ||
        undefined,
      avatarUrl: result.user.photoURL || undefined,
      idToken: credential?.idToken || undefined,
      accessToken: credential?.accessToken || undefined,
    });
  } catch {
    return null;
  }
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

    try {
      const result = await signInWithPopup(auth, provider);
      const user = result.user;
      const firebaseIdToken = await user.getIdToken();
      const credential = GoogleAuthProvider.credentialFromResult(result);

      if (!user.email) {
        throw new Error("Google account did not return an email address.");
      }

      const verified = await verifyGoogleProfileWithBackend({
        firebaseIdToken,
        email: user.email,
        name: user.displayName || user.email.split("@")[0],
        avatarUrl: user.photoURL || undefined,
        idToken: credential?.idToken || undefined,
        accessToken: credential?.accessToken || undefined,
      });
      onSuccess(verified);
    } catch (popupErr: unknown) {
      const popupCode =
        typeof popupErr === "object" && popupErr !== null && "code" in popupErr
          ? String((popupErr as { code?: unknown }).code)
          : "";
      if (
        popupCode === "auth/popup-blocked" ||
        popupCode === "auth/operation-not-supported-in-this-environment"
      ) {
        await signInWithRedirect(auth, provider);
        return;
      }
      throw popupErr;
    }
  } catch (err: unknown) {
    const firebaseCode =
      typeof err === "object" && err !== null && "code" in err
        ? String((err as { code?: unknown }).code)
        : undefined;
    if (
      firebaseCode === "auth/popup-closed-by-user" ||
      firebaseCode === "auth/cancelled-popup-request"
    ) {
      return;
    }
    onError?.(
      err instanceof Error ? err : new Error(String(err) || "Google Sign-In failed.")
    );
  }
}
