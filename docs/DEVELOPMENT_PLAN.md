# Development plan

Status is in [PROGRESS.md](PROGRESS.md).

## Built in the first version

| Phase | Scope | Done when |
|---|---|---|
| 1. Foundation | Structure, configuration, ports, documentation | The stack starts locally |
| 2. Accounts | Sign-in, businesses, roles, invitations, rules, audit log | Isolation and permission tests pass |
| 3. WhatsApp | Webhooks, numbers, sending, templates, delivery states | A signed message is stored once and answered |
| 4. CRM and inbox | Customers, leads, live conversations, takeover | An agent can take over in the browser |
| 5. AI and knowledge | Providers, grounding, handover, documents | Unsupported prices never reach a customer |
| 6. Automations | Builder, engine, follow-ups, opt-out | Follow-ups stop on reply and opt-out |
| 7. Commerce | Products, stock, carts, orders | Stock stays correct after confirm and cancel |
| 8. Analytics | Ad attribution, spend, reports, exports | Figures match stored events |
| 9. Platform | Plans, limits, usage, administration | Limits are enforced |
| 10. Release | Tests, containers, CI, deployment | CI passes and staging works |

## Next: prove that it works

1. Install dependencies, commit both lockfiles and fix whatever the first test run finds.
2. Run the stack locally and complete the end-to-end tests.
3. Push the repository to GitHub, get CI to pass and protect `main`.
4. Check the assumptions in [META_SETUP.md](META_SETUP.md#what-to-verify) against live documentation.
5. Deploy to staging. Test with a Meta test number and a real AI provider.
6. Rehearse the procedures in [OPERATIONS.md](OPERATIONS.md) in staging, including rollback and restore.
7. Have fluent speakers review the Sinhala and Tamil text and replies.
8. Complete the [launch checklist](OPERATIONS.md#before-launch).

## Later

- Payment provider for subscriptions, behind the existing `PaymentProvider` interface
- WhatsApp Embedded Signup, and page subscription for lead forms
- Email delivery of invitations and alerts. Today the owner copies the invitation link
- Automatic retention periods and deletion of a whole business
- Full-text search in messages
- Transcription of voice messages
