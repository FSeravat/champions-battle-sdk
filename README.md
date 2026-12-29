# champions-battle-sdk

An independent, offline C++20 SDK for Champions Battle. This repository is
for the SDK only, not consumer applications, capture services, or a backend.
Normal extraction is intended to work without an internet connection, external
account, API key, or automatic uploads.

## Get the repository

```sh
git clone https://github.com/FSeravat/champions-battle-sdk.git
```

## Current status

This repository is initialized but does not yet contain SDK implementation,
public APIs, builds, or tests. Every release requires both Windows x64 and
Android ARM64. Neither target has a verified build yet. See the
[platform matrix](PLATFORMS.md) for language, package, and release requirements.

## License and affiliation

Apache-2.0 is proposed and pending approval. This repository makes no
Apache-2.0 license grant. See the [license review](LICENSE-REVIEW.md).
Check the [third-party inventory](THIRD-PARTY.md) before adding dependencies
or distributing assets.

Champions Battle SDK is an independent, unofficial project. It is unaffiliated
with and has no endorsement from The Pokémon Company, Nintendo, Game Freak,
or Creatures. The project claims no ownership of Pokémon names, trademarks,
artwork, or game content and grants no rights to them.

## Initialization verification

On 2026-12-29, the following credential-free request returned `HTTP 200`:

```sh
env -i PATH=/usr/bin:/bin HOME=/tmp GIT_TERMINAL_PROMPT=0 curl --disable --silent --show-error --location --output /dev/null --write-out 'HTTP %{http_code}\n' --max-time 20 https://github.com/FSeravat/champions-battle-sdk
```

The existing PR head `65def963188b960523a392779b937ea631fcab50` was
inspected with:

```sh
git ls-tree -r --name-only 65def963188b960523a392779b937ea631fcab50
```

It contained only `README.md` and no consumer applications. The public page
read and this local tree inspection do not verify a clean clone.

A clean anonymous clone remains unverified because cloning was not permitted
in the verification environment. An owner can run the following in a POSIX
environment, using a destination that does not already exist:

```sh
env -i PATH=/usr/bin:/bin HOME=/tmp GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0 git -c credential.helper= clone https://github.com/FSeravat/champions-battle-sdk.git /tmp/champions-battle-sdk-clean
git -C /tmp/champions-battle-sdk-clean rev-parse HEAD
git -C /tmp/champions-battle-sdk-clean status --short
git -C /tmp/champions-battle-sdk-clean ls-files
```

Record the clone result and commit, confirm that the status is empty, and
inspect the files for consumer applications. The default branch may differ
from the PR head inspected above.

## Repository layout

See the [module boundaries and verification guide](docs/architecture.md).
