# Releasing

A tag starting with "v" triggers a GitHub Action to release
the package to TestPyPI and PyPI.

- TestPyPI: all "v" tags, automatically.
- PyPI: only those where the version is purely numeric (without "beta", "rc"...),
  needs manual approval on GH.

## 1. Pre-release checklist

```sh
make check

# CI: newest dependencies and macOS. Needs main pushed first.
gh workflow run weekly.yml
gh run watch

# Real printer
./thermal-printer-ble --status
uv run --with pillow --script ./thermal-printer-ble --feed 1 protocol/font_samples.png

# Is everything the user will notice in CHANGELOG.md? (vX.Y.Z: the previous release)
git log --oneline vX.Y.Z..
```

A good printout has tiny text with no microlines out of order.

## 2. Bump the version

Put today's date in `CHANGELOG.md`.

Edit `version` in `pyproject.toml`, then:

```sh
uv lock
git commit -am "Version X.Y.Z"
```

## 3. Optional: rehearse on TestPyPI

This is useful whenever the dependencies change, or `pyproject.toml` changes.

The tag must match the version in `pyproject.toml`: do step 2 with
`X.Y.ZrcN` first, rehearse, then do step 2 again with `X.Y.Z`.
Tags with a pre-release suffix go only to TestPyPI.

```sh
git tag vX.Y.ZrcN && git push origin main vX.Y.ZrcN
gh run watch
uvx --index https://test.pypi.org/simple/ --index-strategy unsafe-best-match \
    --with pillow --from 'thermal-printer-ble==X.Y.ZrcN' thermal-printer-ble image.png
```

## 4. Release

```sh
git tag vX.Y.Z && git push origin main vX.Y.Z
gh run watch
```

Approve the `pypi` deployment: `gh run view --web`, then "Review deployments".

