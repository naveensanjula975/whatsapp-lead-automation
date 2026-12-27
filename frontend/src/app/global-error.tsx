"use client";

/** Replaces the whole document when the root layout fails, so it cannot use the app's styles. */
export default function GlobalError({ reset }: { reset: () => void }) {
  return (
    <html lang="en">
      <body style={{ fontFamily: "system-ui, sans-serif", margin: "0 auto", maxWidth: "32rem", padding: "6rem 1.5rem" }}>
        <title>LeadFlow AI</title>
        <h1>LeadFlow could not load</h1>
        <p>Your data is safe. Load the page again, and contact support if it keeps happening.</p>
        <button type="button" onClick={reset}>Load again</button>
      </body>
    </html>
  );
}
