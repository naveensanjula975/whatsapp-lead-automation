# AI configuration

## Providers

| Variable | Values | Default |
|---|---|---|
| `AI_PROVIDER` | `mock`, `openai`, `anthropic` | `mock` |
| `EMBEDDING_PROVIDER` | `mock`, `openai` | `mock` |
| `OPENAI_MODEL` | | `gpt-5-mini` |
| `ANTHROPIC_MODEL` | | `claude-sonnet-5-6` |
| `OPENAI_EMBEDDING_MODEL` | | `text-embedding-3-small`, 768 dimensions |
| `VECTOR_BACKEND` | `bruteforce`, `firestore` | `bruteforce` |

Anthropic has no embedding provider here, so `AI_PROVIDER=anthropic` still needs an OpenAI key for embeddings in production.

The mock model uses simple keyword rules. It shows that the flow works, and says nothing about the quality of real answers. The live adapters have not been called yet. Check model names, prices and structured output support with each provider first.

If you change the embedding provider or model, delete and add all knowledge again. Vectors from different models cannot be compared.

## Settings for each business

Under **AI settings**:

| Setting | Default | Effect |
|---|---|---|
| AI replies | On | When off, people answer everything |
| Model | Platform default | Must belong to the active provider |
| Instructions | Empty | Tone and guidance. They cannot override the safety rules |
| Confidence threshold | 0.6 | Below this, a person takes over |
| Hand over complaints | On | Complaints go to a person |

## How a reply is made

1. Skip the AI for stickers, attachments without text, restricted health topics and used-up plans.
2. Collect facts: business profile, up to 8 matching products, up to 5 knowledge sections and the last 16 messages.
3. Ask the model for a structured answer: reply, intent, language, lead score, confidence, products and customer details.
4. Validate the structure. Retry once, then hand over.
5. Update the lead score by rule. The AI can move the score by at most 15 points from the rule's result, by default.
6. Hand over if the customer asked for a person, complained, or the AI is unsure.
7. Check that prices, percentages and links appear in the facts. If not, hand over.
8. Check that nobody took over in the meantime, then send.

If the provider times out, limits requests or has a server fault, the task is retried up to six times and then goes to a person. If the provider refuses the request, for example because of a wrong key or model name, it goes to a person at once.

Common opening questions are cached for 10 minutes. Changing products, stock or knowledge clears the cache.

## Better answers

- Fill in delivery, returns, payment methods and opening hours. Missing facts cause handovers, not guesses.
- Keep products and stock current. The AI reads them on every reply.
- Write knowledge as short questions with answers. Scanned PDFs without text cannot be read.
- Before launch, test real customer questions in English, Sinhala, Tamil and mixed writing, and have a fluent speaker judge the replies. The built-in Sinhala and Tamil phrases need the same review.

## Cost

Tokens count towards the plan. The dashboard shows an estimated cost only if you give the prices, in US dollars per million tokens:

```sh
AI_PRICING='{"your-model":{"input":1.0,"output":4.0}}'
```

Use the provider's current prices. Set a spending limit in the provider's console too.

## Troubleshooting

| Problem | Check |
|---|---|
| Every conversation goes to a person | The `outcome` field in the business's `ai_runs` collection. Common reasons are `low_confidence`, `unverified_price` and `ai_limit_reached` |
| `ai_unavailable` | API key, model name and provider status. The worker log has the error code |
| Knowledge stays on "Processing" | The worker is running |
| Correct prices are rejected | The price must appear in the data as written, for example not as a calculated total |
