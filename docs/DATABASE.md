# Database

Cloud Firestore in Native mode. The backend's Pydantic models in `backend/app/modules/` define every field and are the source of truth. This page explains structure and rules.

Conventions:

- Money is an integer in hundredths of a currency unit, in fields that end in `_minor`.
- Times are UTC. The user interface shows them in the business timezone.
- Tenant documents carry `id`, `business_id`, `created_at` and `updated_at`.

## Collections

### Platform level

| Collection | Id | Contents |
|---|---|---|
| `users` | Firebase uid | Profile and disabled flag |
| `businesses` | generated | Profile, opening hours, AI, messaging and scoring settings |
| `memberships` | `{business}_{uid}` | Role and active flag |
| `invitations` | hash of the token | Email, role, expiry after 7 days. The token itself is never stored |
| `subscriptions` | business id | Plan, status, trial end, overrides |
| `phone_number_routes`, `page_routes` | Meta id | Which business receives this number's or page's webhooks |
| `integration_secrets` | `{business}_{name}` | Encrypted tokens |
| `webhook_events` | hash of the Meta event id | Raw event, status, `expires_at` |
| `scheduled_tasks` | hash of the automation step | Follow-ups and their state. `expires_at` is set when one finishes |
| `dead_letters` | generated | Failed task name, error type, ids only, and `expires_at` |
| `platform_audit_logs` | generated | Administrator actions |

### Under `businesses/{business_id}/`

| Collection | Notes |
|---|---|
| `customers`, `contact_refs` | `contact_refs` maps a phone number or WhatsApp id to one customer |
| `leads`, `activities` | A lead has a status, score, source and first advertisement referral. Activities are its timeline |
| `conversations`, `messages`, `conversation_notes` | `mode` says whether the AI or a person is in control |
| `ai_runs` | One per customer message: status, validated answer and outcome |
| `phone_numbers`, `message_templates` | WhatsApp configuration without tokens |
| `products`, `carts`, `orders`, `appointments` | Variants and stock are inside the product |
| `automations`, `automation_versions`, `automation_runs` | Draft and live graph, immutable versions, step logs |
| `knowledge_documents`, `knowledge_chunks` | Chunks hold text and a 768-dimension embedding |
| `ads`, `ad_spend`, `integrations` | Attribution and Marketing API data |
| `notifications`, `audit_logs` | For the team or one person; who changed what |
| `events`, `daily_stats`, `usage_records`, `invoices` | Analytics facts, daily rollups `{date}_{shard}`, monthly usage `YYYY-MM` |

```mermaid
erDiagram
  BUSINESS ||--o{ MEMBERSHIP : has
  BUSINESS ||--|| SUBSCRIPTION : has
  BUSINESS ||--o{ CUSTOMER : has
  CUSTOMER ||--o{ CONTACT_REF : "identified by"
  CUSTOMER ||--o{ LEAD : becomes
  CUSTOMER ||--o{ CONVERSATION : has
  CONVERSATION ||--o{ MESSAGE : contains
  MESSAGE ||--o| AI_RUN : "answered by"
  LEAD ||--o{ ACTIVITY : has
  LEAD }o--o| AD : "came from"
  CUSTOMER ||--o{ ORDER : places
  ORDER }o--|{ PRODUCT : includes
  AUTOMATION ||--o{ AUTOMATION_VERSION : publishes
  AUTOMATION ||--o{ AUTOMATION_RUN : runs
```

### Storage

- `businesses/{business}/knowledge/{document}.{ext}`
- `businesses/{business}/customers/{customer}/media/…` and `…/outgoing/…`

The bucket is closed to browsers. The API issues links that expire.

## Important values

| Field | Values |
|---|---|
| Lead status | `new`, `contacted`, `qualified`, `interested`, `negotiating`, `converted`, `lost` |
| Lead source | `whatsapp_ad`, `whatsapp_organic`, `lead_form`, `manual` |
| Consent | `unknown`, `inbound` (they wrote first), `opted_in`, `opted_out` |

## Transactions

These operations are atomic:

- creating a business with its owner membership and subscription
- accepting an invitation
- finding or creating a customer from a contact id
- finding or creating the active lead
- storing a message with its conversation counters
- claiming a send, an AI run or a follow-up
- changing an order's status together with stock
- writing an analytics fact with its rollup
- connecting a phone number or page, so that two businesses cannot hold the same one

Calls to Meta and AI providers never happen inside a transaction. Firestore requires all reads before the first write.

## Pagination

Lists return `items` and `next_cursor`. The cursor encodes the last document id, and the server reads one extra row to know whether more exist. The API returns at most 100 rows per page. Offsets are not used, because Firestore bills skipped documents.

## Indexes

[`firebase/firestore.indexes.json`](../firebase/firestore.indexes.json) holds every composite index, the vector index, the TTL policies and the index exemptions for long text. Deploy them with:

```sh
npx firebase-tools@14 deploy --only firestore --project YOUR_PROJECT
```

A new filter and sort combination needs a new index. The emulator does not enforce this, so check in staging. With `VECTOR_BACKEND=firestore`, the vector index on `knowledge_chunks.embedding` must have finished building. If you change `embedding_dimensions`, change the index and process all knowledge again.

## Retention and deletion

| Data | Kept |
|---|---|
| Webhook events | 7 days |
| Invitations | 7 days. The API refuses them from that moment, even before they are removed |
| Follow-ups | Until they are sent, skipped or cancelled, then 30 days |
| Failed tasks | 90 days |
| Customers, leads, conversations | Until the business deletes the customer |
| Orders | Kept for the business's records. Personal data is removed when the customer is deleted |
| Products | Soft deletion with `active: false`, so old orders stay readable |
| Audit logs, analytics | Kept. They hold ids and counts, not message text |
| Backups | According to the backup schedule in [DEPLOYMENT.md](DEPLOYMENT.md) |

The first four are removed by Firestore TTL policies on `expires_at`, which are deployed with the indexes. Removal can lag expiry by about a day. The emulator does not remove anything.

Deleting a customer removes their profile, contact references, leads, activities, conversations, messages, notes, AI runs, follow-ups, appointments, cart and files. It can be repeated safely if it is interrupted. It does not search raw webhook events, which can hold the customer's last messages until they expire, or backups.

There is no automatic deletion of old conversations, because the right period depends on each business and its law. Decide on one before launch. Deleting a whole business is also a manual operation for now.
