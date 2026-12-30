# Initialization verification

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

That environment did not permit cloning. To repeat the check in a POSIX
environment, use a destination that does not already exist.

```sh
env -i PATH=/usr/bin:/bin HOME=/tmp GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0 git -c credential.helper= clone https://github.com/FSeravat/champions-battle-sdk.git /tmp/champions-battle-sdk-clean
git -C /tmp/champions-battle-sdk-clean rev-parse HEAD
git -C /tmp/champions-battle-sdk-clean status --short
git -C /tmp/champions-battle-sdk-clean ls-files
```

Record the clone result and commit, confirm that the status is empty, and
inspect the files for consumer applications. The default branch may differ
from the PR head inspected above.

## FCT-269 follow-up

On 2026-12-30 the following check succeeded in a fresh PowerShell process
with system and global Git configuration, credential helpers and prompts
disabled. The default branch returned `a4e6cb0df98dc337d643adbfcb6786857ec9ff40`.
Status was empty. The tracked tree contained SDK source, documentation,
workflows, tools and tests, including a compile-only consumer. It contained
no consumer application or capture service.

```powershell
$env:GIT_CONFIG_NOSYSTEM='1'
$env:GIT_CONFIG_GLOBAL='NUL'
$env:GIT_TERMINAL_PROMPT='0'
git -c credential.helper= -c core.askPass= clone https://github.com/FSeravat/champions-battle-sdk.git build/anonymous
git -C build/anonymous rev-parse HEAD
git -C build/anonymous status --short
git -C build/anonymous ls-files
```
