# Releasing Skill-Share 0.3.1

The original GitHub release at `v0.3.1` retains its `skill_share-0.3.1-py3-none-any.whl` and matching installers. The packaging revision at `pypi-v0.3.1` uses the PyPI distribution name `skill-share-client`. Keep each build with its own checksums and installers.

## Build locally

Use a reviewed Git checkout on macOS or Linux, Python 3.12, Git, shasum and uv 0.13.6. The script reads the tracked tree at HEAD through Git archive. Commit all intended changes first. Local edits, untracked files, .migration, .superpowers and docs/superpowers stay out of the source ZIP.

```sh
git status --short
git rev-parse HEAD
python3.12 scripts/release.py
(cd releases/0.3.1 && shasum -a 256 -c SHA256SUMS)
```

The first build may fetch setuptools 80.9.0 and wheel 0.45.1. With these cached by uv, repeat offline on the same toolchain and compare both outputs.

```sh
before=$(cat releases/0.3.1/SHA256SUMS)
UV_OFFLINE=1 python3.12 scripts/release.py &&
  test "$before" = "$(cat releases/0.3.1/SHA256SUMS)"
```

The script checks the source ZIP against the Git file list and commit, checks both archives for corruption, compares the CLI module, LICENSE and NOTICE against their source bytes, then installs the wheel in a fresh temporary environment and runs `skill-share --version`. It writes five ignored files under `releases/0.3.1/` and leaves the earlier preview intact.

- `Skill-Share-0.3.1-source.zip` contains the project under one directory.
- `skill_share_client-0.3.1-py3-none-any.whl` installs with `python -m pip install --no-index ./skill_share_client-0.3.1-py3-none-any.whl` from the output directory.
- `install.sh` and `skill-share.rb` pin the wheel checksum.
- `SHA256SUMS` covers all four assets. Compare with a trusted release copy. The ZIP comment contains the source commit, visible with `unzip -z`.

Packaging runs locally without uploading anything. Run the [full verification suite](verification.md) in a Git checkout before approval.

## Owner-controlled publication

Only proceed with authorization. Review the entire repository and history before making it accessible. Archive exclusions do not protect files in Git history. Review GitHub's separate automatic source downloads, notices, container layers, security reporting and GHCR visibility.

1. Protect main and the v0.3.1 tag against unauthorized changes. Configure the GitHub environment named `release` with required owner approval and restrict it to the v0.3.1 tag. Ensure Actions can write releases and packages. An environment name alone does not enforce approval.
2. Merge the reviewed release to main. Record its full 40-character commit SHA. Create the v0.3.1 tag on that exact commit and push it only when authorized. Neither a branch push nor a tag push publishes a release.
3. After reviewing the tag and SHA, the owner can manually dispatch the workflow from the repository using the following command, replacing the placeholder. This starts real publication.

   ```sh
   gh workflow run release.yml --ref v0.3.1 -f approved_commit=REVIEWED_FULL_SHA
   ```

4. Review the pending deployment before approval. The workflow requires the selected tag, its remote commit, current remote main, the checkout and the supplied SHA to match. It accepts lightweight and annotated tags and checks commit identity without a signing requirement. It reruns the complete Verify workflow at that commit before the release job can run.
5. Check the GitHub release attachments, commit and image digests. The three Linux amd64 image names use the lowercase repository path under `ghcr.io/owner/repository` with suffixes `-backend:0.3.1`, `-web:0.3.1` and `-postgres:0.3.1`. The API and scanner use the backend image. The database image includes the project's initialization and peer authentication configuration. Check registry visibility separately. No PyPI publication occurs.

Images are built sequentially before any push. Before pushing, the workflow refuses an existing GitHub release, an existing image tag or an inconclusive registry check. Keep registry write access exclusive during publication to prevent races. Publication across GHCR and GitHub Releases is not atomic. If a push or upload fails, inspect existing tags, digests and any draft before recovery. For a partial release, verify each existing digest against the reviewed build and finish missing uploads manually after approval, or abandon that version. A rerun will refuse to replace existing images. Use a new version for changed contents.

## Optional PyPI publication

This is a separate manual action. Register a pending publisher in PyPI for project `skill-share-client`, owner `the-peretz`, repository `Skill-Share`, workflow `pypi.yml` and environment `pypi`. Protect the environment with a required owner review and restrict deployments to the reviewed tag. Verify name availability and account ownership before proceeding.

For this packaging revision, dispatch `gh workflow run pypi.yml --ref pypi-v0.3.1` and review the protected deployment. The job verifies the original GitHub wheel against the pinned SHA-256 digest, builds and tests the renamed wheel, then compares the module and console entry points. Only the new wheel goes to PyPI via OIDC. No long-lived PyPI token is required.

For subsequent versions, publish the renamed GitHub wheel directly after checking its checksum and tagged source. Update the workflow, protected tag and environment policy before dispatch.
