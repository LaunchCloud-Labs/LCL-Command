# `lcl-command`

Installable LaunchCloud Labs client for employee portal login, Mission Control access, and future SSH handoff.

## Current status

`lcl-command` is now a working MVP:

- running `lcl-command` with no subcommand signs in if needed and then connects automatically
- `login` authenticates against the employee portal bridge with email + PIN
- `status` validates the saved session
- `shell` can now perform autonomous SSH handoff when the portal bridge is configured with runtime SSH credentials
- `deploy` opens a guided deploy wizard that wraps the LCL deploy rail
- `console` is the future Project Arbiter entry point

When the SSH bridge is not configured yet, `shell` falls back to Mission Control guidance.

## Commands

```bash
lcl-command login
lcl-command status
lcl-command shell
lcl-command deploy
lcl-command console
lcl-command logout
lcl-command help
```

## npm

Public release asset install:

```bash
npm install -g https://github.com/LaunchCloud-Labs/LCL-Command/releases/download/v<version>/lcl-command-<version>.tgz
```

Local packaging:

```bash
cd ops/lcl-command-client
npm run check
npm pack
```

Full local release artifact build:

```bash
npm run build:release
```

Global install shape:

```bash
npm install -g lcl-command
```

That plain package-name install is reserved for the npm registry publish step once registry credentials are configured.

## pip

Public release asset install:

```bash
pip install https://github.com/LaunchCloud-Labs/LCL-Command/releases/download/v<version>/lcl_command-<version>-py3-none-any.whl
```

A thin Python wrapper is included under `packaging/python/`. It bundles the Node client and launches it with the local `node` runtime.

Local install test:

```bash
cd ops/lcl-command-client/packaging/python
python3 -m pip install .
lcl-command help
```

## Homebrew

A formula is included under `packaging/homebrew/lcl-command.rb`.

Live tap install:

```bash
brew tap LaunchCloud-Labs/lcl-command
brew install lcl-command
```

## Deploy wizard

`lcl-command deploy` launches the guided deploy flow.

Normal mode:

```bash
lcl-command deploy
```

- default demo uploads target `public_html/demo/<name>`
- the wizard can list existing demo entries and let the user choose or create a subdirectory

Advanced mode:

- available only from the wizard's advanced menu
- requires the four-digit unlock code `1472`
- allows guided uploads to broader FTP paths after explicit confirmation

Runtime requirements:

- approved LaunchCloud shell environment
- local `lcl-deploy` installed on that environment

This deploy surface is intentionally server-side / approved-host oriented. It is not meant to grant broad FTP deploy power on every employee home computer install.

## Environment

- Default bridge endpoint:
  `https://www.launchcloudlabs.com/employment/portal/Employee_Portal/lcl_command_bridge.php`
- Local session file:
  `~/.config/lcl-command/session.json`

### SSH handoff configuration

For autonomous employee login into the company server, configure these on the portal host as runtime environment values rather than committing them into source:

- `LCL_COMMAND_SSH_HOST=100.90.184.23`
- `LCL_COMMAND_SSH_USER=LCL`
- `LCL_COMMAND_SSH_PASSWORD=<shared runtime secret>`
- optional: `LCL_COMMAND_SSH_READY=true`

For employee rollout, the client first uses the built-in macOS `expect` runtime and otherwise falls back to the bundled Python SSH helper when `python3` is already available. The goal is zero extra manual setup for the employee after install.

## Release notes

This packaging layer is intentionally built around the Node reference client so npm, pip, and Homebrew stay aligned while the SSH handoff and employee rollout are finalized.

The GitHub release channel is live now. Public npm and PyPI registry publication still require registry credentials or trusted-publisher setup.

## What employees can use right now

Today, employees can install `lcl-command` immediately with:

```bash
brew tap LaunchCloud-Labs/lcl-command
brew install lcl-command
```

or

```bash
npm install -g https://github.com/LaunchCloud-Labs/LCL-Command/releases/download/v0.4.0/lcl-command-0.4.0.tgz
```

or

```bash
pip install https://github.com/LaunchCloud-Labs/LCL-Command/releases/download/v0.4.0/lcl_command-0.4.0-py3-none-any.whl
```

Plain-name installs are the goal, but they are not live yet:

```bash
npm install -g lcl-command
pip install lcl-command
```

Those two commands start working only after npm/PyPI publication is completed.

## How future updates work

No: a normal GitHub commit does **not** automatically roll out everywhere.

The rollout unit is a **versioned release**. The safe future flow is:

```bash
cd ops/lcl-command-client
python3 scripts/set_version.py 0.2.1
npm run build:release
```

Then publish the new source/release to GitHub:

```bash
gh release create v0.2.1 \
  dist/npm/lcl-command-0.2.1.tgz \
  dist/python/lcl_command-0.2.1-py3-none-any.whl \
  --repo LaunchCloud-Labs/LCL-Command \
  --title "lcl-command v0.2.1"
```

After that:

- Homebrew users get the new version when the tap repo’s formula is updated and they run `brew update && brew upgrade lcl-command`
- npm users get the new version after the npm registry publish step and then run `npm update -g lcl-command`
- pip users get the new version after the PyPI publish step and then run `pip install --upgrade lcl-command`

## What still has to be connected

To make the plain registry installs work, one of these must happen:

- add npm and PyPI credentials
- or configure trusted publishing from `LaunchCloud-Labs/LCL-Command`

Once that is configured, the existing GitHub Actions release workflow can publish npm and PyPI on each tagged release.

## Repository upkeep bot

A scheduled job in this repository keeps LaunchCloud-Labs repositories maintained, including this one. Each run reads one repository through the GitHub API, asks OpenRouter for a single real improvement, and opens a pull request. The repository list comes from the GitHub API on every run. Forks, archived repos, and names listed in `upkeep/exclude.txt` are left out. Default branches are read from the API, so `main` and `master` both work.

The schedule is `17 */6 * * *` UTC (00:17, 06:17, 12:17, 18:17): 28 runs a week. Repositories are sorted by name. Run number `weekday * 4 + hour / 6` (0–27) reviews the repository at that index. With the current org that is one repository per run, so each one is due once a week. The extra runs retry a repository the model skipped. A run opens at most one pull request by default (more only if the org grows past 28 repositories, still capped at 5) and calls the model at most 3 times.

The model may propose a typo or doc fix, a short README section, a missing comment or docstring, a `.gitignore` or `.editorconfig` tidy, a small lint fix, or a tiny obvious bug fix. When it has nothing worth a reviewer's time, that repository is left unchanged. A repository that already has an open upkeep pull request is skipped.

Low-risk docs and root config edits (README and other docs, `.gitignore`, `.editorconfig`) are squash-merged when branch protection allows. Code edits stay open for review. Branch protection that requires reviews will leave even a docs edit open; the log says so.

The default model is OpenRouter `z-ai/glm-5.3`. Set the workflow input `model`, or the `UPKEEP_MODEL` variable, to override it. If that model errors, the run retries once with `z-ai/glm-5.3-flash` (`UPKEEP_FALLBACK_MODEL`). Each run logs prompt tokens, completion tokens, and an estimated cost. When OpenRouter returns a dollar cost on the response, that figure is what the log shows.

### Monthly cost (Estimate)

These figures use the rates this bot was built with: `z-ai/glm-5.3` at about **$0.07 per million input tokens** and **$1.40 per million output tokens**. Treat them as an estimate. The Actions log after each run is the number to trust, because that log uses the dollar cost OpenRouter returns when the response includes one.

- 120 runs a month (4 a day).
- A typical run makes 1 model call of about 2,500 input tokens and 400 output tokens: about **$0.09 per month**.
- The default caps are 3 model calls per run and 700 output tokens. If every run hit those caps with a 4,000-token prompt, the ceiling is about **$0.45 per month**.
- GitHub Actions minutes on this public repository are **$0**.
- The flash fallback is cheaper on output (a conservative list price is $0.15 / $0.50 per million; some OpenRouter providers are lower).

The one-time Dependabot rollout does not call the model.

### What you do to turn it on

1. Confirm the LaunchCloud-Labs org allows fine-grained personal access tokens (Organization settings → Personal access tokens → Settings).
2. GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token.
   - Resource owner: `LaunchCloud-Labs`
   - Repository access: All repositories
   - Permissions:
     - Contents: Read and write
     - Pull requests: Read and write
     - Issues: Read and write (this creates the `upkeep-bot` label)
     - Metadata: Read-only (GitHub selects this automatically)
   - Set an expiration you will remember to rotate. Updating the secret is the rotation step.
3. On `LaunchCloud-Labs/LCL-Command` → Settings → Secrets and variables → Actions → New repository secret:
   - Name: `LCL_UPKEEP_TOKEN`
   - Value: the token from step 2 (`github_pat_...`)
4. Create an OpenRouter API key and add a second repository secret:
   - Name: `OPENROUTER_API_KEY`
   - Value: the OpenRouter key
5. Merge this pull request to `main`. The schedule runs only from the default branch. Actions are already enabled because the release workflow lives here.
6. Optional first check: Actions → upkeep → Run workflow, with `dry_run` on and `only_repos` set to one repository name. Dry-run still calls the model and prints the diff. It does not push a branch or open a pull request.
7. Optional Dependabot rollout: Run workflow with `mode` set to `dependabot`. Run it once with `dry_run` on, then once with `dry_run` off. That opens a pull request on each repository that has a supported manifest or GitHub Actions workflow and does not already have `.github/dependabot.yml`. The config is weekly and caps open Dependabot pull requests at 5 per ecosystem. Docs-style config pull requests are squash-merged unless you turn `auto_merge` off for that run. Repositories with no supported ecosystem are skipped.

Org secrets work too, if `LCL-Command` is one of the repositories that can read them. The names stay `LCL_UPKEEP_TOKEN` and `OPENROUTER_API_KEY`.

Use the fine-grained PAT above. A GitHub App installation token expires in about an hour, which is too short to store for this schedule. Cross-repo writes use `LCL_UPKEEP_TOKEN`. The workflow's default `GITHUB_TOKEN` stays limited to reading this repository.

Nothing in this repository contains either secret.

### Local dry-run

The mocked dry-run, with no network and no secrets:

```bash
python3 scripts/test_upkeep_bot.py
```

A real dry-run against one repository (this spends a fraction of a cent):

```bash
export LCL_UPKEEP_TOKEN=github_pat_...
export OPENROUTER_API_KEY=sk-or-...
python3 scripts/upkeep_bot.py upkeep --dry-run --only HITLAI
```

### Knobs

| Variable | Purpose |
| --- | --- |
| `upkeep/exclude.txt` | Repository names to skip, one per line |
| `UPKEEP_EXCLUDE` | Extra comma-separated names |
| `UPKEEP_MAX_PRS` | Cap pull requests for one run (hard cap 5 for upkeep, 30 for dependabot) |
| `UPKEEP_MODEL` | OpenRouter model, default `z-ai/glm-5.3` |
| `UPKEEP_FALLBACK_MODEL` | Default `z-ai/glm-5.3-flash` |
| `UPKEEP_ONLY_REPOS` | Review only these names and ignore the weekly slot |
| `UPKEEP_AUTO_MERGE` | `false` keeps docs and config pull requests open too |
| `UPKEEP_GIT_NAME` / `UPKEEP_GIT_EMAIL` | Commit author stored by the API. GitHub still shows the token owner as the pusher |

This repository already has `.github/dependabot.yml` for its npm package, the Python package under `packaging/python`, and GitHub Actions. The rollout job sees that file and leaves this repository alone.
