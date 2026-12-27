# Progress

Last updated: 27 December 2026

**Summary:** the code for all ten phases is written. None of it has been run. The project owner asked for code generation without running commands, so nothing has been installed, compiled, linted, type-checked or tested.

| Phase | Code | Tests written | Tests run |
|---|---|---|---|
| 1. Foundation and documentation | Written | | No |
| 2. Accounts, tenants, security | Written | Backend, Firestore rules, browser | No |
| 3. WhatsApp and webhooks | Written | Backend | No |
| 4. CRM and inbox | Written | Backend, components, browser | No |
| 5. AI and knowledge | Written | Backend | No |
| 6. Automations and follow-ups | Written | Backend, workflow editor | No |
| 7. Products and orders | Written | Backend | No |
| 8. Attribution and analytics | Written | Backend | No |
| 9. Plans and administration | Written | Backend, browser | No |
| 10. Tests, containers, CI, deployment | Written | | No |

## Simulated

By default WhatsApp, AI replies, embeddings and ad data are simulated and labelled as such in the interface. The seed creates synthetic customers only. The live adapters exist and have never called a real service.

## Not verified

These rest on general knowledge and were not checked against live documentation:

- versions of dependencies, base images and GitHub Actions
- Graph API version, error codes, and username support in webhooks and sending
- WhatsApp policy on the 24-hour window, marketing consent and AI assistants
- structured output parameters for OpenAI and Anthropic, and model names
- Cloud Run worker pool commands
- Sinhala and Tamil wording, including opt-out words

## Blocked

| Blocked by | Affects |
|---|---|
| No lockfiles. `uv lock` and `npm install` create them | Repeatable builds and CI |
| No Meta app, test number or App Review | Real WhatsApp and ad data |
| No AI provider key | Real answers |
| No cloud project or approval for paid services | Staging and production |
| No payment provider chosen | Charging for subscriptions. Checkout returns 409 |

## Not included

- Embedded Signup, invitation emails, voice transcription and full-text search
- Automatic deletion after a retention period
- Frontend types generated from OpenAPI. The script exists; the code uses hand-written types

## Log

| Date | Change |
|---|---|
| 27 December 2026 | Containers, CI, deployment workflow and documentation written. Appointments added to customer export and deletion after a gap was found while writing the documentation |
