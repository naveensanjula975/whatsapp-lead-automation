import { defineConfig } from "vitest/config";

/** Firestore security rules. Needs the emulator: use `npm run test:rules`, which starts one. */
export default defineConfig({
  test: { environment: "node", include: ["tests/rules/**/*.test.ts"], testTimeout: 15_000, hookTimeout: 30_000 },
});
