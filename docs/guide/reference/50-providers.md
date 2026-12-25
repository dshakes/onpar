# Provider matrix

<!-- Made by tools/agent_docs.py from the code. Edit that, not this. -->

Every model API onpar can use as the model you pay for now: as the baseline in
`onpar prove`, as the judge, and in `onpar cost`. `onpar providers` prints the same
table, and `--json` gives it to a program.

**Most rows are tested on stubs only.** Automated tests send each provider's request
to a server on this machine that replays the reply shown in that provider's
documentation. Four rows have also answered one real short prompt, plain and
streamed: `openai`, `openai-responses`, `anthropic` and `gemini`
([recording](../_runs/providers-live.txt)). Before you rely on one, send it one
short prompt with your own key:

```bash
onpar providers check NAME --model MODEL
```

## What works

| Provider | Name to use | Chat | Streaming | Tools | Images | Tokens counted in a stream | Log format read | Prices checked |
|---|---|---|---|---|---|---|---|---|
| [OpenAI (Chat Completions)](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create.md) | `openai` | yes | yes | yes | yes | yes | Chat Completions | 4 of 4 |
| [OpenAI (Responses)](https://developers.openai.com/api/reference/resources/responses/methods/create.md) | `openai-responses` | yes | yes | yes | yes | yes | Responses | 4 of 4 |
| [Anthropic (Messages)](https://platform.claude.com/docs/en/api/messages) | `anthropic` | yes | yes | yes | yes | yes | Messages | 4 of 4 |
| [Google Gemini (AI Studio)](https://aistudio.google.com/api-reference/generate-content/generate-content.md) | `gemini` | yes | yes | yes | yes | yes | generateContent | 4 of 4 |
| [Google Vertex AI (Gemini)](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/start/quickstart) | `vertex` | yes | yes | yes | yes | yes | generateContent | 3 of 3 |
| [AWS Bedrock (Converse)](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html) | `bedrock` | yes | yes | yes | yes | yes | Converse, and the invocation log | 3 of 3 |
| [Azure OpenAI / Foundry](https://learn.microsoft.com/en-us/azure/foundry/openai/reference) | `azure` | yes | yes | yes | yes | yes | Chat Completions | 4 of 4 |
| [Mistral](https://docs.mistral.ai/api/endpoint/chat) | `mistral` | yes | yes | yes | yes | `?` | Chat Completions | 3 of 3 |
| [Cohere (v2 chat)](https://docs.cohere.com/v2/reference/chat.md) | `cohere` | yes | yes | yes | yes | yes | Chat v2 | 0 of 1 |
| [xAI](https://docs.x.ai/developers/rest-api-reference/inference/chat) | `xai` | yes | yes | yes | yes | yes | Chat Completions | 2 of 2 |
| [DeepSeek](https://api-docs.deepseek.com/api/create-chat-completion) | `deepseek` | yes | yes | yes | `?` | yes | Chat Completions | 2 of 2 |
| [Groq](https://console.groq.com/docs/openai) | `groq` | yes | yes | yes | yes | `?` | Chat Completions | 3 of 3 |
| [Together](https://docs.together.ai/docs/openai-api-compatibility.md) | `together` | yes | yes | yes | yes | `?` | Chat Completions | 3 of 3 |
| [Fireworks](https://docs.fireworks.ai/api-reference/post-chatcompletions.md) | `fireworks` | yes | yes | yes | yes | yes | Chat Completions | 3 of 3 |
| [OpenRouter](https://openrouter.ai/docs/api/reference/overview.md) | `openrouter` | yes | yes | yes | yes | yes | Chat Completions | 5 of 5 |
| [Any OpenAI-compatible endpoint](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create.md) | `compatible` | yes | yes | `?` | `?` | `?` | Chat Completions | 0 of 0 |

`?` means the documentation did not settle it.

## Keys

A key is read when a command names the provider, and only from the environment or,
on a Mac, from a keychain item with the service `onpar` and the provider's name as
the account. It is never written to disk, a log, a receipt or an error. No `.env`
or credentials file is opened. A key is not sent over plain `http` except to this
machine ([ADR-0033](../../adr/0033-one-provider-layer-and-a-key-only-when-named.md)).

| Name | Key, first one set wins | Also needs |
|---|---|---|
| `openai` | `OPENAI_API_KEY` | nothing |
| `openai-responses` | `OPENAI_API_KEY` | nothing |
| `anthropic` | `ANTHROPIC_API_KEY` | nothing |
| `gemini` | `GEMINI_API_KEY`, `GOOGLE_API_KEY` | nothing |
| `vertex` | `ONPAR_VERTEX_TOKEN` | `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` |
| `bedrock` | `AWS_BEARER_TOKEN_BEDROCK`, `AWS_SECRET_ACCESS_KEY` | `AWS_REGION` |
| `azure` | `AZURE_OPENAI_API_KEY` | nothing |
| `mistral` | `MISTRAL_API_KEY` | nothing |
| `cohere` | `CO_API_KEY` | nothing |
| `xai` | `XAI_API_KEY` | nothing |
| `deepseek` | `DEEPSEEK_API_KEY` | nothing |
| `groq` | `GROQ_API_KEY` | nothing |
| `together` | `TOGETHER_API_KEY` | nothing |
| `fireworks` | `FIREWORKS_API_KEY` | nothing |
| `openrouter` | `OPENROUTER_API_KEY` | nothing |
| `compatible` | `ONPAR_API_KEY` | nothing |

## Use one

```bash
# collect the answers you get today, and compare a local model with them
onpar prove evalset.json --incumbent-provider anthropic --incumbent-model MODEL \
    --candidate-endpoint http://127.0.0.1:8080/v1 --candidate-model MODEL

# what a month costs there, beside this machine
onpar cost qwen3.5-9b --provider anthropic --provider-model MODEL --mtok-in 50 --mtok-out 10
```

The first `prove` command sends your eval set to that provider and is billed. onpar sends nothing to
a provider you did not name.

One comparison, as it printed:

<!-- run: cost -->

## Prices

US dollars per million tokens. Each was read on the provider's own page on the date
shown. Prices change: check the page before you decide anything on them. A row that
could not be confirmed has no number.

Give your own with `--prices FILE` or `ONPAR_PRICES`: a JSON list of rows with
`provider`, `model`, `input` and `output`. Yours are used first, and are marked as
yours.

| Provider | Model | Input | Cached input | Output | Checked | Source | Note |
|---|---|---|---|---|---|---|---|
| `openai` | `gpt-6.3-astra` | $8 | $0.4 | $40 | 2026-12-25 | [page](https://developers.openai.com/api/docs/pricing) |  |
| `openai` | `gpt-6.2-sol` | $2 | $0.1 | $10 | 2026-12-25 | [page](https://developers.openai.com/api/docs/pricing) |  |
| `openai` | `gpt-6.1-terra` | $1 | $0.05 | $5 | 2026-12-25 | [page](https://developers.openai.com/api/docs/pricing) |  |
| `openai` | `gpt-6-luna` | $0.1 | $0.01 | $0.5 | 2026-12-25 | [page](https://developers.openai.com/api/docs/pricing) |  |
| `anthropic` | `claude-fable-5-2` | $8 | $0.2 | $40 | 2026-12-25 | [page](https://platform.claude.com/docs/en/about-claude/pricing) |  |
| `anthropic` | `claude-opus-5-6` | $4 | $0.2 | $20 | 2026-12-25 | [page](https://platform.claude.com/docs/en/about-claude/pricing) |  |
| `anthropic` | `claude-sonnet-5-6` | $2 | $0.1 | $10 | 2026-12-25 | [page](https://platform.claude.com/docs/en/about-claude/pricing) |  |
| `anthropic` | `claude-haiku-5-5` | $0.1 | $0.01 | $0.5 | 2026-12-25 | [page](https://platform.claude.com/docs/en/about-claude/pricing) |  |
| `gemini` | `gemini-4-carbon` | $4 | $0.2 | $20 | 2026-12-25 | [page](https://ai.google.dev/gemini-api/docs/pricing) | Output includes thinking tokens. |
| `gemini` | `gemini-4-neon` | $3 | $0.15 | $15 | 2026-12-25 | [page](https://ai.google.dev/gemini-api/docs/pricing) | Output includes thinking tokens. |
| `gemini` | `gemini-helium` | $1.5 | $0.075 | $7.5 | 2026-12-25 | [page](https://ai.google.dev/gemini-api/docs/pricing) | Output includes thinking tokens. |
| `gemini` | `gemini-4-hydrogen` | $1.5 | $0.075 | $7.5 | 2026-12-25 | [page](https://ai.google.dev/gemini-api/docs/pricing) | Output includes thinking tokens. |
| `vertex` | `gemini-4-neon` | $3 | $0.15 | $15 | 2026-12-25 | [page](https://cloud.google.com/vertex-ai/generative-ai/pricing) | Global endpoint. Other locations cost 1.1 times this. |
| `vertex` | `gemini-4-hydrogen` | $1.5 | $0.075 | $7.5 | 2026-12-25 | [page](https://cloud.google.com/vertex-ai/generative-ai/pricing) | Global endpoint. Other locations cost 1.1 times this. |
| `vertex` | `gemini-helium` | $1.5 | $0.075 | $7.5 | 2026-12-25 | [page](https://cloud.google.com/vertex-ai/generative-ai/pricing) | Global endpoint. Other locations cost 1.1 times this. |
| `bedrock` | `global.anthropic.claude-opus-5-6` | $4 | $0.2 | $20 | 2026-12-25 | [page](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrockFoundationModels/current/us-east-1/index.json) | us-east-1 list, global inference profile. In-region costs 1.1 times this. |
| `bedrock` | `global.anthropic.claude-sonnet-5-6` | $2 | $0.1 | $10 | 2026-12-25 | [page](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrockFoundationModels/current/us-east-1/index.json) | us-east-1 list, global inference profile. In-region costs 1.1 times this. |
| `bedrock` | `global.anthropic.claude-haiku-5-5` | $0.1 | $0.01 | $0.5 | 2026-12-25 | [page](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrockFoundationModels/current/us-east-1/index.json) | us-east-1 list, global inference profile. In-region costs 1.1 times this. |
| `azure` | `gpt-6.3-astra` | $8 | $0.4 | $40 | 2026-12-25 | [page](https://prices.azure.com/api/retail/prices) | East US, Global deployment. Data Zone costs 1.1 times this. Long prompts cost more; the threshold is not confirmed. |
| `azure` | `gpt-6.2-sol` | $2 | $0.1 | $10 | 2026-12-25 | [page](https://prices.azure.com/api/retail/prices) | East US, Global deployment. Data Zone costs 1.1 times this. Long prompts cost more; the threshold is not confirmed. |
| `azure` | `gpt-6.1-terra` | $1 | $0.05 | $5 | 2026-12-25 | [page](https://prices.azure.com/api/retail/prices) | East US, Global deployment. Data Zone costs 1.1 times this. Long prompts cost more; the threshold is not confirmed. |
| `azure` | `gpt-6-luna` | $0.1 | $0.01 | $0.5 | 2026-12-25 | [page](https://prices.azure.com/api/retail/prices) | East US, Global deployment. Data Zone costs 1.1 times this. Long prompts cost more; the threshold is not confirmed. |
| `mistral` | `mistral-large-4-0` | $0.7 | $0.07 | $2.1 | 2026-12-25 | [page](https://mistral.ai/pricing/api) | Regional processing costs 1.1 times this. |
| `mistral` | `mistral-5-flash` | $0.21 | $0.025 | $0.6 | 2026-12-25 | [page](https://mistral.ai/pricing/api) | Regional processing costs 1.1 times this. |
| `mistral` | `mistral-5-nano` | $0.105 | $0.0125 | $0.3 | 2026-12-25 | [page](https://mistral.ai/pricing/api) | Regional processing costs 1.1 times this. |
| `cohere` | `command-a-plus-05-2026` | `?` | `?` | `?` | not verified | [page](https://cohere.com/pricing) | No price was found on an official page. |
| `xai` | `grok-4.7` | $2 | $0.5 | $6 | 2026-12-25 | [page](https://docs.x.ai/docs/models) |  |
| `xai` | `grok-4.3` | $1.25 | $0.2 | $2.5 | 2026-12-25 | [page](https://docs.x.ai/docs/models) |  |
| `deepseek` | `deepseek-flash` | $0.3 | $0.006 | $1.2 | 2026-12-25 | [page](https://api-docs.deepseek.com/quick_start/pricing) | Peak rate. Off-peak is half: outside 01:00-04:00 and 06:00-10:00 UTC on weekdays. |
| `deepseek` | `deepseek-v4-pro` | $1.32 | $0.044 | $3.96 | 2026-12-25 | [page](https://api-docs.deepseek.com/quick_start/pricing) | Peak rate. Off-peak is half: outside 01:00-04:00 and 06:00-10:00 UTC on weekdays. |
| `groq` | `openai/gpt-oss-120b` | $0.33 | `?` | $0.71 | 2026-12-25 | [page](https://console.groq.com/docs/models) |  |
| `groq` | `openai/gpt-oss-20b` | $0.17 | `?` | $0.36 | 2026-12-25 | [page](https://console.groq.com/docs/models) |  |
| `groq` | `qwen/qwen3.8-27b` | $0.8 | `?` | $4 | 2026-12-25 | [page](https://console.groq.com/docs/models) | A preview model. |
| `together` | `zai-org/GLM-5.3` | $1.26 | $0.234 | $3.96 | 2026-12-25 | [page](https://docs.together.ai/docs/serverless-models) | US-only processing costs 1.25 times this. |
| `together` | `moonshotai/Kimi-K3.1-Pro` | $2 | $0.2 | $10 | 2026-12-25 | [page](https://docs.together.ai/docs/serverless-models) | US-only processing costs 1.25 times this. |
| `together` | `deepseek-ai/DeepSeek-V4.1-Flash-1214` | $0.24 | $0.0048 | $0.96 | 2026-12-25 | [page](https://docs.together.ai/docs/serverless-models) | US-only processing costs 1.25 times this. |
| `fireworks` | `accounts/fireworks/models/glm-5p3` | $1.4 | $0.26 | $4.4 | 2026-12-25 | [page](https://docs.fireworks.ai/serverless/pricing) |  |
| `fireworks` | `accounts/fireworks/models/glm-5p3-flash` | $0.15 | $0.03 | $0.5 | 2026-12-25 | [page](https://docs.fireworks.ai/serverless/pricing) |  |
| `fireworks` | `accounts/fireworks/models/kimi-k3` | $3 | $0.3 | $15 | 2026-12-25 | [page](https://docs.fireworks.ai/serverless/pricing) |  |
| `openrouter` | `openai/gpt-6.2-sol` | $2 | $0.1 | $10 | 2026-12-25 | [page](https://openrouter.ai/api/v1/models) |  |
| `openrouter` | `anthropic/claude-sonnet-5.6` | $2 | $0.1 | $10 | 2026-12-25 | [page](https://openrouter.ai/api/v1/models) |  |
| `openrouter` | `google/gemini-4-neon` | $3 | $0.15 | $15 | 2026-12-25 | [page](https://openrouter.ai/api/v1/models) |  |
| `openrouter` | `x-ai/grok-4.7` | $2 | $0.5 | $6 | 2026-12-25 | [page](https://openrouter.ai/api/v1/models) |  |
| `openrouter` | `deepseek/deepseek-v4.1-flash` | $0.05 | $0.018 | $0.24 | 2026-12-25 | [page](https://openrouter.ai/api/v1/models) |  |

## What differs between them

- **OpenAI (Responses)**: Sent with store: false. The API keeps responses by default.
- **Anthropic (Messages)**: API version 2026-10-21, which accepts no temperature: answers are at the model's own sampling.
- **Google Gemini (AI Studio)**: Newer models ignore temperature without saying so.
- **Google Vertex AI (Gemini)**: The token is what `gcloud auth print-access-token` prints. onpar does not run gcloud for you.
- **AWS Bedrock (Converse)**: Signed with AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY and AWS_SESSION_TOKEN, or a Bedrock API key. ~/.aws is not read.
- **Azure OpenAI / Foundry**: The model is your deployment's name, so its price is looked up only if you name it after the model.
- **xAI**: Reasoning tokens are reported beside the completion tokens. onpar adds them.
- **Groq**: A message's `name` is dropped: Groq refuses it.
- **OpenRouter**: Usage always arrives in a stream. An error can follow a 200.
- **Any OpenAI-compatible endpoint**: What it supports depends on the server.

## Not confirmed

- **Google Gemini (AI Studio)**: the stream's exact wire form: the page describes it and shows no sample
- **Google Vertex AI (Gemini)**: alt=sse on Vertex
- **Azure OpenAI / Foundry**: the error body's wrapper
- **Mistral**: the error body
- **Mistral**: usage in a stream
- **xAI**: the base URL: not written on the pages read
- **Groq**: usage in a stream
- **Together**: usage in a stream
- **Together**: the name of the output limit
- **Fireworks**: the error body

## Logs you already have

`onpar distill --import FILE` also reads OpenAI and Anthropic batch files, and exports
from OpenTelemetry (GenAI spans), LangSmith, Langfuse, Helicone and LiteLLM. Text is
redacted before anything is stored, and a record that cannot be redacted is dropped.
The documentation of the last three shows no complete sample record, so those readers
were written from field lists and may need a fix for your export.

The capture gateway, `onpar observe`, records OpenAI Chat Completions,
OpenAI Responses and Anthropic Messages. For Gemini, Bedrock or Cohere in their own
format, import logs instead.

Next: [use onpar from your coding agent](../agents/05-any-agent.md).
