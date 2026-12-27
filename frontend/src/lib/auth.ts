"use client";

import { FirebaseError } from "firebase/app";
import {
  createUserWithEmailAndPassword, GoogleAuthProvider, sendEmailVerification, sendPasswordResetEmail,
  signInWithEmailAndPassword, signInWithPopup, updateProfile,
} from "firebase/auth";

import { firebase } from "@/lib/firebase";

const MESSAGES: Record<string, string> = {
  "auth/invalid-credential": "The email or password is not correct.",
  "auth/user-not-found": "The email or password is not correct.",
  "auth/wrong-password": "The email or password is not correct.",
  "auth/user-disabled": "This account has been disabled. Contact support.",
  "auth/email-already-in-use": "An account with this email already exists. Sign in instead.",
  "auth/weak-password": "Choose a stronger password.",
  "auth/too-many-requests": "Too many attempts. Wait a few minutes, then try again.",
  "auth/network-request-failed": "Cannot reach the sign-in service. Check your connection.",
  "auth/popup-blocked": "Your browser blocked the Google window. Allow pop-ups for this site and try again.",
  "auth/popup-closed-by-user": "The Google window was closed before you signed in.",
  "auth/cancelled-popup-request": "The Google window was closed before you signed in.",
  "auth/account-exists-with-different-credential": "This email already uses a password. Sign in with it instead.",
  "auth/operation-not-allowed": "This sign-in method is not turned on for this project.",
};

export function authMessage(error: unknown) {
  if (error instanceof FirebaseError) return MESSAGES[error.code] ?? "Sign-in did not work. Try again.";
  return "Sign-in did not work. Try again.";
}

export const signIn = (email: string, password: string) =>
  signInWithEmailAndPassword(firebase().auth, email, password);

export const signInWithGoogle = () => signInWithPopup(firebase().auth, new GoogleAuthProvider());

export async function register(name: string, email: string, password: string) {
  const { user } = await createUserWithEmailAndPassword(firebase().auth, email, password);
  await updateProfile(user, { displayName: name });
  await sendEmailVerification(user);
}

export async function resendVerification() {
  const user = firebase().auth.currentUser;
  if (user) await sendEmailVerification(user);
}

export async function requestPasswordReset(email: string) {
  try {
    await sendPasswordResetEmail(firebase().auth, email);
  } catch (error) {
    // Never reveal whether an account exists.
    if (error instanceof FirebaseError && error.code === "auth/user-not-found") return;
    throw error;
  }
}

/** Only paths inside this site, so a crafted link cannot send people elsewhere after sign-in. */
export function safeNext(value: string | null) {
  if (!value?.startsWith("/")) return "/app";
  try {
    // Parse as the browser will: it drops tabs and newlines, and reads a backslash as a slash.
    const base = "https://internal.invalid";
    const url = new URL(value, base);
    // Removing dot segments can leave "//host", which would be another site.
    if (url.origin !== base || url.pathname.startsWith("//")) return "/app";
    return `${url.pathname}${url.search}${url.hash}`;
  } catch {
    return "/app";
  }
}
