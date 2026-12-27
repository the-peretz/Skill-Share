## Guided AWS installation

The source archive now includes the executable AWS installer, Terraform stack and private database setup tasks. Start with an offline preview from the extracted project directory.

```sh
./deploy-aws.sh --dry-run
```

Read the [AWS prerequisites and costs](https://github.com/the-peretz/Skill-Share/blob/v0.3.1/deployment/terraform/stack/guided.md) before running `./deploy-aws.sh`. This is for new installations. The workflow was exercised with a mock AWS provider, local image builds and PostgreSQL over TLS. A live AWS deployment remains unverified.

## Downloads

Verify the four downloadable assets against SHA256SUMS. The ZIP contains the full project. The wheel, install.sh and Homebrew formula install the CLI. See the [client guide](https://github.com/the-peretz/Skill-Share/blob/v0.3.1/docs/clients.md) and [project demo](https://the-peretz.github.io/Skill-Share/).

No database schema change is required from v0.3.0.
