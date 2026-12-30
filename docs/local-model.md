# Connect a model gateway

After creating the administrator account, follow **Configure the LLM gateway** on Discover or open **Manage → LLM gateway**. Setup is optional. Without a model, people can submit and review skills, but publication waits for evaluation.

1. Enter an OpenAI-compatible **Base URL**, including the version prefix, for example `https://gateway.example.org/v1`. Skill-Share appends `/chat/completions`. Leave out credentials, query strings and fragments.
2. Enter the **Model ID** exactly as served by the gateway. Enter an **API key** only if the service expects a bearer token.
3. Choose **Test connection**. The API sends a short synthetic prompt and checks for a completed assistant response. No workspace content is used.
4. Choose **Save gateway**. Saving tests the settings again before activating them. Each test can incur provider charges. If either fails, verify the address, model and key. A failed probe leaves the existing settings in place.
5. Try **Open Playground** or retry pending checks from the skill details. The change takes effect immediately for new model calls without a rebuild. Other signed-in users can refresh Discover to update availability.

Only connect a service authorized to receive workspace content. Evaluation sends SKILL.md and case inputs. Playground, drafting and AI review send the submitted instructions or text. The same connection serves authorized MCP assistance. Changing it during an evaluation discards that attempt and uses the normal retry policy.

A saved key is write-only. Choose **Keep saved key**, **Replace key** or **Remove key**. Changing the base URL requires replacement or removal. **Disable gateway → Disable and delete** removes the saved connection and key. Calls already sent may finish. Disable or rotation here does not revoke tokens at the provider.

## Operator controls

The administrator page accepts public HTTPS endpoints. The API resolves the hostname on each call, rejects nonpublic results and connects to the checked IP using the original hostname for TLS. Redirects are refused. To permit a trusted local endpoint, set `MODEL_ALLOWED_BASE_URLS` to its exact API base URL. Separate multiple URLs with commas. Recreate the API after changing the list. Plain HTTP exposes prompts and keys on the network, so reserve it for isolated services.

Existing deployments can keep setting `MODEL_BASE_URL` and `MODEL_NAME` with an optional `MODEL_API_KEY`. This operator override makes the page read-only and takes precedence over the saved connection. Clear all three and recreate the API to resume portal control, including any previously saved connection. Never commit credentials.

Run one API process. Migration 0009 adds an encrypted settings field to the installation record in PostgreSQL. Saving and disabling update this field and the audit log in a single transaction. The API switches the live connection after commit. If the transaction rolls back, the previous connection remains active.

By default the first save generates an installation-specific Fernet encryption key at `/gateway/master.key` in the persistent API-only `gateway` volume. The file belongs to the API user (UID 10001) with mode 0600. Disabling removes the encrypted connection and leaves this encryption key in place. Protect the host and Docker access. See [backup and recovery](operations.md#gateway-and-identity-key-recovery).

For a secret manager, supply a unique Fernet key as a read-only file before the first save. Set `MODEL_ENCRYPTION_KEY_FILE` to its path inside the API container. For example, if the host file is readable by UID 10001, add this Compose override.

```yaml
services:
  api:
    environment:
      MODEL_ENCRYPTION_KEY_FILE: /run/secrets/gateway.key
    volumes:
      - /etc/skill-share/gateway.key:/run/secrets/gateway.key:ro
```

The file contains a URL-safe base64-encoded 32-byte key, as produced by `cryptography.fernet.Fernet.generate_key()`. Keep this separate from the model provider API key. When moving an existing installation to a secret manager, supply its original encryption key.

## Request limits

| Use | Output tokens | Time limit | Response size |
| --- | --- | --- | --- |
| Connection test, evaluation, Playground | 512 | 30 seconds | 64 KiB |
| Drafting, AI review, supporting files, repair | 8,000 by default | 4 minutes | 512 KiB |

Requests send `max_tokens` and `temperature: 0`. If the provider answers HTTP 400 and its error names `max_tokens`, `max_completion_tokens` or `temperature`, Skill-Share tries once more with `max_completion_tokens` and no temperature, as newer reasoning models require. It remembers which form worked for each base URL and model until the API restarts. Only 512-token requests change what is remembered. Because `max_completion_tokens` also counts hidden reasoning, this form adds 4,096 tokens to the limits above. An answer is still rejected when the provider reports more visible tokens than the limit. If it reports no reasoning token count, an answer longer than eight characters for each token of the limit is rejected.

An answer cut off at the limit is discarded. Playground and assistance report "The answer was longer than the limit", and an evaluation case fails with a model error.

Some models allow fewer than 8,000 output tokens, and some servers refuse a request when the prompt plus the output limit exceeds the model's context window. In both cases the connection test, evaluation and Playground can work while drafting and AI review report "Model unavailable". Set `MODEL_MAX_OUTPUT_TOKENS` to a value the model accepts and recreate the API. It takes a whole number from 512 to 32,000 and applies to the second row of the table. The time and size limits stay the same, so a high value helps only a model that can write that much within four minutes.

The bundled Nginx waits 270 seconds for `/api/assist`, `/api/authoring` and `/mcp`. Give any other proxy or load balancer in front of them a read or idle timeout of at least that long. The AWS load balancer in this repository already allows 300 seconds. MCP clients may apply their own shorter timeouts.

## Local evaluation with Ollama

The example below runs Ollama on the same Compose network. It needs disk space for model weights and enough memory for inference. Check the model's license and resource requirements before installation. The example deliberately uses a separate local file so a normal startup never downloads weights.

Save the following as `compose.model.yaml` next to `docker-compose.yml`.

```yaml
services:
  model:
    image: ollama/ollama:latest
    volumes:
      - models:/root/.ollama
  api:
    environment:
      MODEL_ALLOWED_BASE_URLS: http://model:11434/v1
volumes:
  models:
```

Start the model service, retrieve the model once and start the rest of the application.

```sh
export COMPOSE_FILE=docker-compose.yml:compose.model.yaml
docker compose up -d model
docker compose exec -T model ollama pull qwen2.5:1.5b
docker compose up -d --build
```

The separator above is for macOS and Linux. Keep the same Compose file selection for later starts and stops. In **Manage → LLM gateway**, enter `http://model:11434/v1` and `qwen2.5:1.5b`. Leave the API key blank, test and save.

## Check a publication

1. Sign in and submit [Meeting summary](../examples/meeting-summary/SKILL.md) using the two [example cases](../examples/meeting-summary/cases.json).
2. Inspect the exact files in the pending version. Check that scanning finished successfully. If it was submitted before configuration, retry the checks.
3. Review the result of each case. Model output varies. A missing required fragment should keep the version pending. Fix the instructions or the model configuration and repeat the checks.
4. Have an administrator approve the version. Verify that a member with access can download it and a member outside the allowed team cannot.

A remote endpoint receives the instruction and prompts needed for inference. Only enable a provider authorized to receive that data. The automatic tests use a disposable response fixture for repeatability. They do not measure the quality of a particular model.
