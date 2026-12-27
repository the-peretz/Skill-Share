# Skill-Share CLI

Connect to your organization's [Skill-Share](https://github.com/the-peretz/Skill-Share) server to discover approved AI skills and sync their files. The CLI requires Python 3.10 or newer. The web portal and server are installed separately.

Install with `pipx install skill-share-client` or run `python -m pip install skill-share-client` in a fresh virtual environment.

```sh
skill-share login --origin https://skills.example.org
skill-share search meeting
skill-share install meeting-summary
skill-share sync
```

Replace the sample origin and skill name with values from your installation. Verify the device code in your browser. Review files before using them with an AI agent.

See the [client guide](https://github.com/the-peretz/Skill-Share/blob/main/docs/clients.md) for setup, local change protection and troubleshooting.
