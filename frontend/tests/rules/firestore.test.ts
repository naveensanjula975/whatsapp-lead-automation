import { readFileSync } from "node:fs";

import { assertFails, assertSucceeds, initializeTestEnvironment, type RulesTestEnvironment } from "@firebase/rules-unit-testing";
import { collection, deleteDoc, doc, getDoc, getDocs, query, setDoc, updateDoc, where } from "firebase/firestore";
import { afterAll, beforeAll, beforeEach, describe, it } from "vitest";

let env: RulesTestEnvironment;

beforeAll(async () => {
  env = await initializeTestEnvironment({
    // A separate project, so a seeded local database is never cleared.
    projectId: "demo-leadflow-rules",
    firestore: { rules: readFileSync(new URL("../../../firebase/firestore.rules", import.meta.url), "utf8"), host: "localhost", port: 8080 },
  });
});
afterAll(() => env.cleanup());

const LIVE = ["conversations", "messages", "conversation_notes", "leads"];
const PRIVATE = ["customers", "orders", "ai_runs", "audit_logs", "knowledge_chunks", "integrations", "scheduled_tasks"];

beforeEach(async () => {
  await env.clearFirestore();
  await env.withSecurityRulesDisabled(async (context) => {
    const db = context.firestore();
    const put = (path: string, data: object) => setDoc(doc(db, path), data);
    await put("businesses/a", { status: "active" });
    await put("businesses/b", { status: "active" });
    await put("businesses/stopped", { status: "suspended" });
    await put("memberships/a_alice", { active: true, role: "owner" });
    await put("memberships/b_bob", { active: true, role: "owner" });
    await put("memberships/a_former", { active: false, role: "sales_agent" });
    await put("memberships/stopped_alice", { active: true, role: "owner" });
    for (const name of [...LIVE, ...PRIVATE]) await put(`businesses/a/${name}/1`, { id: "1" });
    await put("businesses/stopped/leads/1", { id: "1" });
    await put("businesses/a/notifications/team", { recipient: "team" });
    await put("businesses/a/notifications/alice", { recipient: "alice" });
    await put("businesses/a/notifications/other", { recipient: "other" });
  });
});

const as = (uid: string, email_verified = true) => env.authenticatedContext(uid, { email_verified }).firestore();

describe("live collections", () => {
  it.each(LIVE)("a member can read %s, and nobody else can", async (name) => {
    const path = `businesses/a/${name}/1`;
    await assertSucceeds(getDoc(doc(as("alice"), path)));
    await assertSucceeds(getDocs(collection(as("alice"), `businesses/a/${name}`)));
    await assertFails(getDoc(doc(as("bob"), path)));
    await assertFails(getDocs(collection(as("bob"), `businesses/a/${name}`)));
    await assertFails(getDoc(doc(as("former"), path)));
    await assertFails(getDoc(doc(as("alice", false), path)));
    await assertFails(getDoc(doc(env.unauthenticatedContext().firestore(), path)));
  });

  it.each(LIVE)("a member cannot write %s", async (name) => {
    const db = as("alice");
    await assertFails(setDoc(doc(db, `businesses/a/${name}/2`), { id: "2" }));
    await assertFails(updateDoc(doc(db, `businesses/a/${name}/1`), { id: "x" }));
    await assertFails(deleteDoc(doc(db, `businesses/a/${name}/1`)));
  });

  it("a suspended business is closed to its members", () =>
    assertFails(getDoc(doc(as("alice"), "businesses/stopped/leads/1"))));
});

describe("everything else", () => {
  it.each(PRIVATE)("%s is available only through the API", (name) =>
    assertFails(getDoc(doc(as("alice"), `businesses/a/${name}/1`))));

  it("nobody can read or grant memberships", async () => {
    await assertFails(getDoc(doc(as("alice"), "memberships/a_alice")));
    await assertFails(setDoc(doc(as("bob"), "memberships/a_bob"), { active: true, role: "owner" }));
  });

  it("platform administrators have no back door to customer data", () => {
    const admin = env.authenticatedContext("root", { email_verified: true, super_admin: true }).firestore();
    return assertFails(getDoc(doc(admin, "businesses/a/messages/1")));
  });
});

describe("notifications", () => {
  it("shows the team's and the member's own", async () => {
    const all = collection(as("alice"), "businesses/a/notifications");
    await assertSucceeds(getDocs(query(all, where("recipient", "in", ["team", "alice"]))));
    await assertFails(getDocs(all));
    await assertFails(getDoc(doc(as("alice"), "businesses/a/notifications/other")));
  });
});
