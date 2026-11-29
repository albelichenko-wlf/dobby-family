# Architecture

```mermaid
flowchart LR
  Family --> Telegram
  Telegram <--> Hermes["Hermes gateway on GCP VM"]
  Hermes <--> Model["Configured model provider"]
  Hermes --> CLI["Dobby Calendar CLI"]
  CLI --> Setup["Installed Hermes setup module"]
  CLI <--> Calendar["Configured shared Google Calendar"]
  Setup --> State["Private Hermes runtime state"]
  Repo["GitHub source and offline tests"] -. manual release .-> CLI
```

Hermes runs the Telegram gateway and model integration on the production Compute Engine VM. This repository tracks the Calendar scripts and skill instructions. Gmail and Drive are roadmap integrations for Dobby. The broader upstream examples in the Calendar skill describe Hermes capabilities.

| Repository file | Runtime role |
| --- | --- |
| `calendar/SKILL.md` | Instructions for the Hermes Google Workspace skill, including the family profile restrictions |
| `calendar/family_calendar.py` | Calendar OAuth entry point, metadata lookup, and paginated week listing |
| `calendar/family_calendar_write.py` | Upcoming events, create, move, and explicitly confirmed delete |
| `calendar/hermes_setup_reference.py` | Reference for the Hermes-provided `setup.py` and its private storage helpers |

Hermes invokes the scripts from its installed skill's `scripts/` directory. The read script imports the installed `setup.py` and uses Hermes' Google client dependencies. The Calendar OAuth grant is read/write. The CLI requires an approved shared calendar ID in `DOBBY_CALENDAR_ID`. OAuth initiation also requires the approved account in `DOBBY_GOOGLE_ACCOUNT`. Supply both through private Hermes runtime configuration. The Google account's actual grants determine what the token can access. Calendar data and write effects live in Google. Rolling back the VM or code cannot undo a Google Calendar write.

Hermes configuration, OAuth material, session data, and logs belong to the runtime. GitHub and Codespaces contain source, locked development dependencies, and synthetic tests. The exact production service name, paths, and backup inventory belong in the operator's private release records.
