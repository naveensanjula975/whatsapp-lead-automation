import { getApps, initializeApp } from "firebase/app";
import { connectAuthEmulator, getAuth, type Auth } from "firebase/auth";
import { connectFirestoreEmulator, getFirestore, type Firestore } from "firebase/firestore";

// These values identify the project and are public by design. Access is controlled by the
// backend and by Firestore rules. Next.js needs each variable written out in full.
const config = {
  apiKey: process.env.NEXT_PUBLIC_FIREBASE_API_KEY,
  authDomain: process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN,
  projectId: process.env.NEXT_PUBLIC_FIREBASE_PROJECT_ID,
  storageBucket: process.env.NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET,
  appId: process.env.NEXT_PUBLIC_FIREBASE_APP_ID,
};

let services: { auth: Auth; db: Firestore } | undefined;

/** Created on first use in the browser, so building the app needs no Firebase settings. */
export function firebase() {
  if (services) return services;
  const existing = getApps()[0];
  const app = existing ?? initializeApp(config);
  const auth = getAuth(app);
  const db = getFirestore(app);
  if (!existing && process.env.NEXT_PUBLIC_USE_FIREBASE_EMULATORS === "true") {
    connectAuthEmulator(auth, "http://localhost:9099", { disableWarnings: true });
    connectFirestoreEmulator(db, "localhost", 8080);
  }
  services = { auth, db };
  return services;
}
