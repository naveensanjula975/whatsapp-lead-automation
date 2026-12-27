# Operations

For the people who keep LeadFlow running after it is deployed: what to watch, what to do when something breaks, and what to check before launch.

> These procedures were written from the code and have not been rehearsed. Try each one in staging before you depend on it, and correct this page where it is wrong.

## What to watch

### Uptime checks

Call both addresses every minute from outside Google Cloud. Alert after two failures in a row.

| Address | A failure means |
|---|---|
| `/api/v1/health/ready` | The API cannot reach Redis or Firestore. `checks` in the response shows which |
| `/api/v1/health/background` | No worker or no scheduler has run for five minutes, so messages are not answered and follow-ups are not sent |

If Redis is down, both fail. If only `background` fails, look at the worker and Beat. Do not restart the API because `background` fails: the API is not the cause.

### Logs

Logs are JSON. In Cloud Logging, filter by `severity` and by the event name in `jsonPayload.message`, for example `jsonPayload.message="task_dead_lettered"`.

| Event | Severity | Meaning | Alert when |
|---|---|---|---|
| `task_dead_lettered` | ERROR | A task failed permanently. `task` names it | Any |
| `unhandled_error` | ERROR | A request ended with status 500 | Any |
| `webhook_enqueue_failed` | ERROR | A webhook was stored but not queued. It is queued again within minutes | Several in 5 minutes |
| `firestore_not_ready` | ERROR | The readiness check could not read Firestore | Covered by the uptime check |
| `dependency_unavailable` | WARNING | A user got status 503 because a connected service failed | More than a few per minute |
| `graph_error` | WARNING | Meta returned an error. `graph_code` has its code | A sudden rise |
| `message_failed` | WARNING | A WhatsApp message was not sent. `error_code` has the reason | A sudden rise |
| `cache_unavailable`, `rate_limiter_unavailable` | WARNING | Redis did not answer. Rate limits are not applied until it does | Covered by the uptime check |

A user who reports an error can give you its request id. Search the logs for it.

Also set alerts for Redis memory above 70%, the API's 5xx rate, and budgets at Google Cloud and the AI provider.

### Admin area

**Admin, Integration health** shows Redis, the worker and scheduler, waiting and failed webhooks, and failed tasks. **Admin, Failed tasks** lists each failure with ids only, never message text.

## When something breaks

### Messages are not answered

1. Open **Admin, Integration health**.
2. If the worker and scheduler are not running, look at the logs of `leadflow-worker` and `leadflow-beat`, then deploy the last working version again.
3. If webhooks are waiting and the worker runs, it is busy or the queue was lost. Waiting webhooks are queued again every two minutes.
4. If webhooks have failed, see the next section.
5. If no webhooks arrive at all, check the webhook status in Meta's app dashboard and look for responses with status 403, which mean that `META_APP_SECRET` is wrong.

After a long stop, the worker sends everything that is still allowed. The 24-hour window and consent are checked again before each send.

### Webhooks failed

A webhook counts as failed when every retry has failed. It is deleted 7 days after it arrived, so act before then.

1. Find the cause under **Admin, Failed tasks** and in the log at that time.
2. Fix it.
3. Choose **Retry failed webhooks**. Each click handles up to 200.

Work that was already done is not repeated. A customer can receive an answer to an old message, so for failures older than a few hours consider answering by hand.

### Redis was lost or emptied

1. Restore Redis and check `/api/v1/health/ready`.
2. Webhooks and follow-ups return by themselves, because Firestore holds them.
3. Messages that were only queued stay on "Queued", and AI replies and knowledge imports that were waiting do not run. Ask each affected business to check recent conversations, send again where needed, and add unfinished knowledge again.

### Messages to one business's customers fail

Look at `error_code` in `message_failed`.

| Code | Action |
|---|---|
| `whatsapp_190` | The access token expired or was revoked. The owner reconnects the number under **Integrations** |
| `messaging_window_closed`, `consent_required`, `customer_opted_out` | Working as intended. Do not work around it |
| `template_not_approved` | Meta paused or rejected the template. Choose another |
| `unknown_send_outcome` | The connection dropped while sending. Check WhatsApp before you send again |
| `retries_exhausted` | Meta was unavailable for longer than the retries last. Send again |

Failed messages are never sent again automatically.

### The AI provider is down

Tasks are retried up to six times. Then the conversation goes to a person and staff are notified. Nothing is lost, but staff need to answer. If it lasts, tell the businesses, or turn off AI replies under **AI settings**.

### Stop all sending

Scale the worker to zero. Webhooks are still accepted and stored.

```sh
gcloud run worker-pools update leadflow-worker --region REGION --instances 0
```

Check this command in staging first. To stop one business, suspend it under **Admin, Businesses**.

### A secret was exposed

Replace it first and investigate afterwards. Cloud Run reads secrets when an instance starts, so deploy all three services after every change.

| Secret | Steps |
|---|---|
| `META_APP_SECRET` | Reset it in Meta's app settings, add the new version in Secret Manager and deploy. Webhooks get 403 in between, and Meta sends them again |
| `META_WEBHOOK_VERIFY_TOKEN` | Add a new value, deploy, and enter it in Meta's webhook settings |
| `CREDENTIAL_ENCRYPTION_KEYS` | [Rotate the keys](SECURITY.md#rotate-credential-keys). If the database may have been read too, every business must also create new Meta tokens |
| A business's Meta token | The business revokes it in Meta and reconnects the number |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | Create a new key, deploy, delete the old one, and check the provider's usage page |
| `REDIS_URL` | Change the password and deploy. Queued tasks contain ids, not message text |

If a user's account was taken over, disable the user under **Admin, Users** and read the business's audit log.

### Personal data was exposed

Contain it, keep the logs, and tell the person responsible for privacy at once. Many laws set a short deadline for notifying authorities and customers. Write down who that person is before launch.

### A release is faulty

Follow [Roll back](DEPLOYMENT.md#roll-back). For lost or damaged data, follow [Backup and recovery](DEPLOYMENT.md#backup-and-recovery).

## Routine work

| How often | Task |
|---|---|
| Daily | Look at **Integration health** and **Failed tasks** |
| Weekly | Review the update pull requests from Dependabot. Merge only when CI passes |
| Monthly | Compare AI and Google Cloud costs with the budget. Review the list of platform administrators |
| Every quarter | Check Meta's changelog and the end date of the Graph API version in use |
| Twice a year | Rehearse a restore and a key rotation in staging |

## Before launch

Every item needs a name and a date.

**The software works**

- [ ] Both lockfiles are committed and CI passes on `main`
- [ ] The end-to-end tests pass, and a real message has gone through staging and back
- [ ] Every point in [What to verify](META_SETUP.md#what-to-verify) was checked against Meta's documentation
- [ ] Sinhala and Tamil text, opt-out words and AI answers were reviewed by fluent speakers
- [ ] A load test in staging covers the traffic you expect

**It can be operated**

- [ ] Uptime checks and log alerts reach a person, also at night if you promise that
- [ ] Backups run, and a restore was rehearsed
- [ ] A rollback was rehearsed
- [ ] Production deployments need approval from a second person, and `main` accepts only changes that passed CI

**It is safe and lawful**

- [ ] The list in [SECURITY.md](SECURITY.md#before-launch) is complete
- [ ] A lawyer replaced the placeholder text on the privacy and terms pages
- [ ] A retention period for conversations is decided, and somebody carries it out, because the application does not
- [ ] `SECURITY.md` names a security contact
