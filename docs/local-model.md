# Local evaluation with Ollama

Skill-Share uses a model selected by the operator. A browser or an uploaded skill cannot set the destination. Leave the provider unset if you do not want content sent to a model. In that mode administrators can review submissions, and versions wait for evaluation.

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
      MODEL_BASE_URL: http://model:11434/v1
      MODEL_NAME: qwen2.5:1.5b
      MODEL_API_KEY: ""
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

The separator above is for macOS and Linux. Keep the same Compose file selection for later starts and stops. If using another OpenAI-compatible service, supply its base URL including the version prefix and its model ID. Supply a key through operator configuration only when the service requires it. Do not commit credentials.

## Check a publication

1. Sign in and submit [Meeting summary](../examples/meeting-summary/SKILL.md) using the two [example cases](../examples/meeting-summary/cases.json).
2. Inspect the exact files in the pending version. Check that scanning finished successfully. If it was submitted before configuration, retry the checks.
3. Review the result of each case. Model output varies. A missing required fragment should keep the version pending. Fix the instructions or the model configuration and repeat the checks.
4. Have an administrator approve the version. Verify that a member with access can download it and a member outside the allowed team cannot.

A remote endpoint receives the instruction and prompts needed for inference. Only enable a provider authorized to receive that data. The automatic tests use a disposable response fixture for repeatability. They do not measure the quality of a particular model.
