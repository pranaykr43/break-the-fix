# Break the Fix

A team of six AI agents that turns a customer complaint into a tested fix, built with Google's
Agent Development Kit (ADK). The agents do the thinking. Plain code decides what happens next. A human
has the last word.

**[Watch it repair a real website](https://health-center.duckdns.org/lab).** Break the booking system of a
[health centre app](https://github.com/pranaykr43/IITI_HEALTH_CENTER), then see how the team found and fixed it.
The breaks and checks on that page run live. The AI's work is a recording of a real run.

## How it works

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

## The ideas behind it

- **Agents think, code decides.** No agent chooses the next step, so none can skip a check.
- **No proof, no block.** The bar raiser can reject a fix only with a test that really fails and names a broken
  rule, or with an unsafe line that is really in the change. Everything else becomes a note.
- **"No bug" is questioned once.** A test that passes may have missed the point, so the reproducer is asked whether
  it really recreates the complaint.
- **Code shows what changed.** It runs the old and new app through many simple situations and lists the differences
  for the bar raiser and the human.
- **A watcher keeps score.** The fixer starts with 100 points and loses some for going in circles or touching files
  it should not. Below 50 it is stopped. A human can bypass most rules for one run, with a written reason.
- **Few tools each.** Triage reads untrusted customer text, so it has no tools at all. Only the fixer can change
  code, and only inside the app's source folder.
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
```

They are free and offline: a scripted stand-in replaces Gemini, so every path through the pipeline can be tested,
including bad fixes, false alarms and crashes. They need the health centre app, as described above. GitHub runs them on every push.

## Where things are

| Path | Purpose |
|---|---|
| `pipeline/graph.py` | The order of steps and every decision |
| `pipeline/agents.py`, `pipeline/prompts/` | The agents, their tools and their instructions |
| `pipeline/watcher.py`, `pipeline/watcher_rules.py` | The score, and what costs points |
| `pipeline/apps.py` | Each app the team can repair: its language, test runner and safety rules |
| `pipeline/workspace.py` | The private copy of the app, and the comparison with the original |
| `pipeline/models.py` | Switches to a backup model when one is busy |
| `sample_app/`, `store_app/` | The practice shops |
| `bugs/`, `hidden_tests/`, `scenarios/` | Bugs to plant, tests that grade, situations to compare (**spoilers**) |
| `exam/` | Measures how good the bar raiser is |

## Limits

- **It is not a full sandbox.** Tests written by the AI run on your computer. They are filtered and never see API
  keys, and JavaScript also runs under Node's permission model. Use only the practice complaints until this runs in
  a container.
- Tickets and merge requests are files. Nothing is sent to Jira or GitHub yet.
- All bugs so far were planted on purpose, not taken from a project's history.

## License

MIT. See [LICENSE](LICENSE).
