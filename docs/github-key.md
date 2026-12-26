# The key for pull requests

`pull_request.py` shows a finished repair to people as a real pull request on GitHub. For that it needs a key that opens
**one repository and nothing else**. Making one takes about two minutes.

## Make it

1. Open [this page](https://github.com/settings/personal-access-tokens/new?name=break-the-fix&description=Opens+pull+requests+with+repairs&expires_in=30&contents=write&pull_requests=write). The name, the 30 days and the two permissions are already filled in.
2. Under **Repository access**, choose **Only select repositories** and pick `IITI_HEALTH_CENTER`.
3. Under **Permissions**, check that only these are there: **Contents** and **Pull requests**, both *Read and write*, and
   **Metadata**, which GitHub adds by itself.
4. Click **Generate token** and copy it. GitHub shows it only once.
5. Open `.env` in this folder and add a line: `GITHUB_REPAIR_KEY=` followed by the key.

`.env` is never uploaded. Do not paste the key into a chat or a commit. If it ever gets out, delete it on
[this page](https://github.com/settings/personal-access-tokens), and it stops working at once.

## Use it

```bash
python pull_request.py change-counts --look    # shows the pull request, needs no key
python pull_request.py change-counts           # shows it, and opens it if you type yes
```

Then decide on GitHub: **merge** it if you agree, or **close** it and write why.

## What it can and cannot do

| | |
|---|---|
| Opens the pull request | Only plain code, after a person types yes. No agent gets the key |
| Goes to | A new `practice/...` branch that holds the bad release. Never `main`, and never the live website |
| May change | At most 5 files, only `.js` and `.sql` in `src/` |
| Merge, or change a branch that exists | There is no code for it here |
| The key itself | Could do more than this program does: anybody who has it can write to that one repository, `main` too. That is why it ends after 30 days |

The pull request carries your name, because it is your key. The commit with the repair says that the AI team wrote it.

## Who checks the repair

GitHub does, on its own computer, with the health centre's
[repair.yml](https://github.com/pranaykr43/IITI_HEALTH_CENTER/blob/main/.github/workflows/repair.yml): it runs the app's
tests and plays the outage before the repair, with it, and with twice the history. The judge comes from `main`, so a
repair cannot change it.
