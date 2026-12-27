# Meta and WhatsApp setup

LeadFlow uses the official WhatsApp Business Cloud API and Marketing API only. You do not need Meta to develop: the default configuration simulates both.

> The Meta details in this project were written without checking live documentation or calling the real API. Work through [What to verify](#what-to-verify) with a test number before you connect customers.

## 1. Create the app

1. Create a Business app at [developers.facebook.com](https://developers.facebook.com) and add the WhatsApp product.
2. Link it to a verified Meta Business portfolio.
3. Copy the App Secret into `META_APP_SECRET`.
4. Choose a long random value for `META_WEBHOOK_VERIFY_TOKEN`.
5. Set `WHATSAPP_PROVIDER=meta`, and `MARKETING_PROVIDER=meta` for campaign data. Restart the API, worker and Beat.

To serve other companies' numbers, the app needs Meta's App Review and probably Tech Provider status. Allow several weeks.

## 2. Configure webhooks

- Callback URL: `https://YOUR_API/api/v1/webhooks/whatsapp`
- Verify token: the value of `META_WEBHOOK_VERIFY_TOKEN`

| Object | Field | Used for |
|---|---|---|
| WhatsApp Business Account | `messages` | Customer messages and delivery states |
| WhatsApp Business Account | `message_template_status_update` | Template approval |
| Page | `leadgen` | Facebook lead forms |

For the Page object, use the same callback URL. The page itself must also be subscribed to the app, which LeadFlow does not do for you.

Meta needs a public HTTPS address. For a test from your computer, use a tunnel to port 8000 and set the real `META_APP_SECRET`.

## 3. Connect a number

Create a system user in Meta Business settings, give it the WhatsApp account, and create a long-lived token with `whatsapp_business_messaging` and `whatsapp_business_management`.

In LeadFlow, open **Integrations** and enter the phone number id, the WhatsApp Business Account id and the token. LeadFlow then:

1. asks Meta whether the number belongs to that account
2. subscribes the app to the account's webhooks
3. stores the token encrypted

A number can belong to one LeadFlow business at a time. Embedded Signup is not included yet, so ids and tokens are entered by hand.

## 4. Message templates

Follow-ups outside the 24-hour window need an approved template. Create one under **Templates**, or import existing ones with **Update from Meta**. Automations can use only templates without variables.

## 5. Advertisements

When someone writes from a click-to-WhatsApp ad, the webhook contains the ad id, headline and click id. LeadFlow stores these on the lead.

Campaign names and spend need the Marketing API: under **Integrations**, choose **Connect ads** and add a token with `ads_read`. Lead forms also need the page id and `leads_retrieval`. Without the token, the campaigns page still counts leads per ad, and shows spend as unavailable.

A lead form contact can be messaged only if the form recorded consent. Add a question to the form with the field name set under **Integrations** (`whatsapp_opt_in` by default), and an answer such as "Yes".

## What to verify

Check each point against Meta's current documentation. The code location shows what to change.

| Topic | What the code assumes | Where |
|---|---|---|
| Graph API version | `v24.0` | `META_GRAPH_VERSION` |
| Service window | Free-form messages for 24 hours after the customer's last message | `messaging/policy.py` |
| Marketing messages | Explicit opt-in. LeadFlow adds its own weekly limit; Meta applies further limits | `messaging/policy.py` |
| AI use | Meta restricts general-purpose AI chatbots on the platform. Assistants that serve a business's own customers are allowed, with a way to reach a person | Product rules |
| Usernames | A customer may have no visible phone number. The code reads `user_id` and `from_user_id`, and sends with `recipient` | `messaging/webhooks.py`, `messaging/meta.py` |
| Error codes | Which codes are temporary | `messaging/meta.py` |
| Template statuses | Unknown statuses count as disabled | `messaging/meta.py` |
| Media hosts | Files come from Meta's known domains | `messaging/meta.py` |

## Troubleshooting

| Problem | Check |
|---|---|
| Webhook verification fails | The verify token matches, and the URL ends in `/api/v1/webhooks/whatsapp` |
| Webhooks return 403 | `META_APP_SECRET` belongs to the same app, and no proxy changes the body |
| Webhooks return 200 but no conversation appears | The worker is running, and the number is connected. Look at **Admin, Integration health** and [failed webhooks](OPERATIONS.md#webhooks-failed) |
| "This number does not belong to the WhatsApp Business Account" | You entered the phone number id, not the phone number |
| Messages fail with `whatsapp_190` | The token expired. Reconnect the number |
| A message says it was not confirmed | The connection dropped while sending. Check the conversation in WhatsApp before you send it again |
