# Break the Fix

Two teams of AI agents, built with Google's Agent Development Kit (ADK). One turns a customer complaint into a
tested fix. The other finds the cause of an outage and proves it with an experiment. The agents do the thinking.
Plain code decides what happens next. A human has the last word.

**[Watch it repair a real website](https://health-center.duckdns.org/lab).** Break the booking system of a
[health centre app](https://github.com/pranaykr43/IITI_HEALTH_CENTER), then see how the team found and fixed it.
The breaks and checks on that page run live. The AI's work is a recording of a real run.

## From a complaint to a fix

```mermaid
flowchart TD
    A[Customer complaint] --> B[Triage<br/>pulls out the problem]
    B --> C[Reproducer<br/>writes a test that shows it]
    C --> D{Code runs the test}
    D --> E[Master<br/>bug, not a bug, or ask a human]
    E -->|bug| F[Fixer<br/>finds the cause, changes the code]
    F --> G{Code runs all tests}
    G -->|fail| F
    G -->|pass| H[Bar raiser<br/>tries to break the fix]
    H -->|rejected with proof| F
    H --> I[Acceptance<br/>checks every criterion]
    I -->|not met| F
    I --> J{Code does the final check}
    J --> K[Merge request<br/>waits for a human]
```

When the team cannot prove a fix, it stops and writes down what it knows for a human.

**See a real result:** [the ticket](examples/double-booking/jira.md),
[the merge request](examples/double-booking/merge_request.md) and
[the full log](examples/double-booking/log.txt) of one run. The bug let two patients book the same doctor at the
same time.

## From an alarm to its cause

```mermaid
flowchart TD
    A[The alarm rings] --> G[Graph reader<br/>who waited, and since when]
    A --> L[Log reader<br/>which page and query]
    A --> C[Change reader<br/>what the release changed]
    A --> R{Code plays the outage again<br/>to see that it can be repeated}
    G & L & C & R --> D[Detective<br/>names one suspect]
    D --> E{Code plays the outage again<br/>without the suspect}
    E -->|alarm still rings| D
    E -->|quiet, the suspect is a program| H[Incident report<br/>waits for a human]
    E -->|quiet, the suspect is a change| F[Repairer<br/>repairs it and keeps the feature]
    F --> T{Code plays the outage again<br/>with the repair, then with twice the data}
    T -->|alarm rings, or a page looks different| F
    T -->|quiet| H
    H -->|a person types yes| P[Pull request<br/>GitHub plays the outage again]
    P --> M[A person merges or closes it]
```

A release holds several changes, and a suspicious one is not always guilty. So nobody has to believe the detective:
code takes the suspect out and plays the same outage again on a practice copy of the
[health centre app](https://github.com/pranaykr43/IITI_HEALTH_CENTER), with real code, a real database and real
waiting times. If the alarm still rings, the idea was wrong and that suspect is cleared.

The three outages in `incidents/` have different kinds of causes: a missing index next to a harmless lookalike, a page
that is slow outside of the database, and a release that is innocent.
[Read the recorded investigations](https://health-center.duckdns.org/lab).

## The ideas behind it

- **Agents think, code decides.** No agent chooses the next step, so none can skip a check.
- **No proof, no block.** The bar raiser can reject a fix only with a test that really fails and names a broken
  rule, or with an unsafe line that is really in the change. Everything else becomes a note.
- **No source, no fact.** Every fact about an outage names the lines of evidence behind it. Code checks that they exist.
- **An idea is tested, not discussed.** The cause of an outage counts only if the outage is gone without it.
- **"No bug" is questioned once.** A test that passes may have missed the point, so the reproducer is asked whether
  it really recreates the complaint.
- **Code shows what changed.** It runs the old and new app through many simple situations and lists the differences
  for the bar raiser and the human.
- **A watcher keeps score.** The fixer starts with 100 points and loses some for going in circles or touching files
  it should not. Below 50 it is stopped. A human can bypass most rules for one run, with a written reason.
- **Few tools each.** Triage reads untrusted customer text, so it has no tools at all. Only the fixer can change
  code, and only inside the app's source folder.
- **The judge is somewhere else.** A repair becomes a pull request. GitHub plays the outage again on its own computer, with
  a judge that the repair cannot change. No agent has the key, and the code cannot merge.
- **It always ends.** Rounds, tool calls, model calls and time all have limits.

## Results so far

Repairs of the health centre on 2026-12-25 with `gemini-3.5-flash-lite`, the smallest free model used here. Hidden
tests, which the agents never see, grade every fix.

| Bug | Runs | Fix passed the hidden tests |
|---|---|---|
| Two patients get the same doctor at the same time | 1 | 1 |
| Every visit is shown 30 minutes late | 2 | 1 |
| One message arrives five times | 2 | 1 |
| Any patient can cancel somebody else's visit | 1 | 1 |

What went wrong in the other two:

- **A wrong "not a bug".** The agent's test did not recreate the slow sending in the complaint, so it passed. That
  is why "no bug" is now questioned once.
- **A failed hidden test.** The exercise was unfair: it had a second planted bug that nobody reported. It was replaced.

A seventh run is not counted: it was stopped by hand because the bigger models kept timing out.

Six runs on four planted bugs are far too few for a success rate. The reviewer has its own measurements in
[exam/](exam/README.md), including the ideas that did not help.

### Outages

Investigations on 2026-12-26 with the same small model. Code compares the answer with the real cause, which no agent sees.

| Outage | Runs | Solved | First suspect was right |
|---|---|---|---|
| A missing index, next to a harmless lookalike | 4 | 1 | 3 |
| Slow, but mostly outside of the database | 2 | 1 | 2 |
| The release is innocent, a program floods the site | 2 | 2 | 0 |

- **The experiment earned its place.** With the innocent release, the detective accused a harmless change first, in both
  runs. The alarm still rang without that change, so the team kept looking until it found the program.
- **A proven cause, but no repair.** Our database tool answered nothing when the agent asked it to create an index. The
  agent took that for a yes. The tool now says that it only explains.
- **No outage to study.** The computer was busy and the outage did not come back in the same way. The team now plays it
  a second time before it hands over.
- **Two repairs that worked, and still were wrong.** Both ended the outage in every replay. One created its index above the
  table, so a new clinic could not have opened. The other wrote over a different index and did not say so. We found them
  while preparing the first pull request. Every replay now starts by comparing the database before and after the repair.

Each failure led to a change in the harness. Eight runs, four of them solved, are far too few for a success rate.

## Run it

You need Python 3.12 and a [free Gemini key](https://aistudio.google.com/apikey).

```bash
git clone https://github.com/pranaykr43/break-the-fix.git
cd break-the-fix
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then put your key in .env
python run.py feedback/coupon-total-changes.md
```

Each run gets a folder in `output/` with a full log. It ends in one of three ways:

| File | Meaning |
|---|---|
| `merge_request.md` and `fix.patch` | Fixed, with proof, waiting for a human |
| `needs_human.md` | It stopped, and this says why |
| `not_a_bug.md` | The app follows its business rules |

Then grade the fix with the hidden tests:

```bash
python check.py coupon-total-changes
```

`feedback/` has seven complaints about two small practice shops: one easy bug, five harder ones, and a question that
is not a bug.

### Investigate an outage

```bash
python investigate.py incidents/report-program.json
```

It needs the health centre app too, as described below. Each run plays the outage three to five times and takes about
three minutes. It ends with `incident_report.md`, and `fix.patch` if there was something to repair, or with
`needs_human.md`. `python investigate.py --record report-program` makes a fresh outage first.

### Open a pull request with the repair

```bash
python pull_request.py change-counts --look
```

This shows the pull request without sending anything. To open it for real you need
[a key that opens only one repository](docs/github-key.md), and you have to type yes. It goes to a practice branch that
holds the bad release, never to `main`.

### Repair the health centre

Clone [the app](https://github.com/pranaykr43/IITI_HEALTH_CENTER) next to this folder as `health-center`, or set
`HEALTH_CENTER` to its path. It needs Node.js 24 and `npm ci`.

```bash
python record.py double-booking
```

This plants the bug in a private copy, lets the team repair it, grades the fix and saves the run for the website.
Runs that go wrong are saved too.

## Tests

```bash
python -m pytest
python -m pytest -m alone -n 0
```

They are free and offline: a scripted stand-in replaces Gemini, so every path through both teams can be tested,
including bad fixes, false alarms and crashes. The second command plays a
real outage for about two minutes. It measures waiting times, so nothing else should run beside it. They need the health centre app, as described above. GitHub runs them on every push.

## Where things are

| Path | Purpose |
|---|---|
| `pipeline/graph.py` | The order of steps and every decision |
| `pipeline/agents.py`, `pipeline/prompts/` | The agents, their tools and their instructions |
| `pipeline/watcher.py`, `pipeline/watcher_rules.py` | The score, and what costs points |
| `pipeline/apps.py` | Each app the team can repair: its language, test runner and safety rules |
| `pipeline/workspace.py` | The private copy of the app, and the comparison with the original |
| `pipeline/models.py` | Switches to a backup model when one is busy |
| `outage/graph.py`, `outage/agents.py`, `outage/prompts/` | The same for the team that investigates outages |
| `outage/incident.py`, `incidents/` | The evidence of an outage, and how each reader gets to see it |
| `outage/replay.py` | Plays an outage again, without a suspect or with a repair |
| `pull_request.py`, `outage/github.py` | Shows a repair to people on GitHub, and the few things allowed there |
| `sample_app/`, `store_app/` | The practice shops |
| `bugs/`, `hidden_tests/`, `scenarios/` | Bugs to plant, tests that grade, situations to compare (**spoilers**) |
| `exam/` | Measures how good the bar raiser is |

## Limits

- **It is not a full sandbox.** Tests written by the AI run on your computer. They are filtered and never see API
  keys, and JavaScript also runs under Node's permission model. Use only the practice complaints until this runs in
  a container.
- Repairs of outages can become real pull requests. Tickets and the merge requests of the first team are still files.
- All bugs and outages so far were planted on purpose, not taken from a project's history.
- The outages are played with invented visitors on one computer. Each has exactly one cause. Real ones can have several.

## License

MIT. See [LICENSE](LICENSE).
