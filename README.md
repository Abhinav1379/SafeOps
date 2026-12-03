# SafeOps

**Understand your Windows PC before changing anything.** Monitor resources, inspect processes, analyze storage and preview personal-file organization in one native desktop application.

![SafeOps dashboard showing live resource cards and system information](docs/screenshots/dashboard.png)

*Existing capture of the running app. Measurements and available sensors depend on the computer; these are not promised readings for your PC.*

## Install and open

Use **Windows 10/11** and **Python 3.11+ with Tcl/Tk**. SafeOps runs as your normal user and does not request administrator privileges.

Open PowerShell in this project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

No activation or PowerShell execution-policy change is needed. Run only the last command on later visits. For a console-free launch after setup:

```powershell
.\.venv\Scripts\pythonw.exe SafeOps.pyw
```

A shortcut created for another PC is not portable. Start from these commands rather than relying on a copied `.lnk` file. Standalone EXE/installer packaging is not included.

## A safe first session

1. Open **Dashboard** and give the resource counters a moment to collect readings. Unavailable sensors are labelled rather than replaced with guesses.
2. Visit **Monitor** for recent CPU, memory, disk and network activity. **Processes** shows accessible process information.
3. In **Storage**, choose a personal folder to scan. Review folder sizes, file types, largest files and duplicate groups. A scan does not delete files.
4. In **Organizer**, choose a dedicated folder of ordinary personal documents and build a preview. Review every proposed source and destination.
5. Apply changes only if you want that exact plan. The confirmation starts unchecked. Review the result and audit history afterward.

<details>
<summary>Monitor, organization preview and confirmation</summary>

![SafeOps resource monitoring](docs/screenshots/monitor.png)

![Organization preview using temporary demonstration documents](docs/screenshots/organizer.png)

![Explicit confirmation with approval unchecked](docs/screenshots/confirmation.png)

The organization captures use temporary demonstration documents and stop before approval; they do not show an executed batch.

</details>

## Find the right page

| Page | Purpose |
| --- | --- |
| **Dashboard / Monitor** | Current readings and short in-memory resource history |
| **Processes** | Inspect accessible processes; termination requires a separate validated confirmation |
| **Storage** | Scan personal folders and compare eligible duplicate files using full hashes |
| **Organizer** | Preview top-level personal-file moves and approved folder creation |
| **Network** | Local adapter information and explicit DNS/TCP diagnostics |
| **Diagnostics** | Read-only Windows inventory, accessible startup entries and bounded event summaries |
| **Reports / History** | Preview exports and review the local audit journal |
| **Settings** | Appearance, refresh interval, thresholds and history retention |

## How changes are handled

**Preview → review → confirm → execute → verify → report.**

Approvals are bound to one plan and are single-use. Changed files, destinations or process identities invalidate the operation. SafeOps refuses existing destination files, protected/system/application folders, scripts/executables, links and other unsupported targets. It does not elevate, force access or weaken checks when permission is denied.

- Scanning and ordinary inspection are read-only. DNS/TCP probes run only when you request them.
- There is no automatic cleanup, file deletion or speculative repair.
- File organization stays within one source tree/volume and handles top-level ordinary personal files.
- A batch can partially complete if a later action fails. Completed work is reported; there is no automatic rollback.
- **Undo** covers the latest verified move batch in the current session. Changed files or occupied original locations are refused. Process termination cannot be undone.
- Report exports require approval and never overwrite an existing file.

## Common fixes and limits

| Situation | What it means / what to do |
| --- | --- |
| GPU, temperature or other reading is Unavailable | That sensor/provider is missing or inaccessible. SafeOps does not install drivers or invent values. |
| Folder or operation is refused | Choose a dedicated ordinary personal-file folder. Protected locations and uncertain identities are intentionally rejected. |
| Preview or confirmation expired | Create a new preview and review the current targets. |
| UI takes time to update | Allow initial sampling; adjust the refresh interval in **Settings**. Denied/slow providers can leave some data unavailable. |
| Missing Python package / window will not open | Use the project's `.venv` commands above and a Python installation with Tcl/Tk. Run `main.py` in the terminal to see startup errors. |

Scans stop at 200,000 ordinary files; largest-file tables display up to 500 rows. Organization is limited to 5,000 proposed moves per batch. Skipped/denied files are outside duplicate comparisons. GPU support varies, and only one primary GPU is sampled. Diagnostics do not certify Windows integrity, antivirus state, drive health or update compliance. This is not a general repair or startup-management tool.

## Local data and privacy

Settings and `history.sqlite3` normally live in `%LOCALAPPDATA%\SafeOps`. Monitoring history and current scan results stay in memory unless exported. The audit journal records action details and identities needed to explain and verify operations; it does not store file contents or passwords.

There are no accounts, cloud sync, telemetry or remote administration. Network diagnostics are explicit actions. Windows permissions and native handle availability can prevent operations; uncertain results are reported rather than treated as success.

## Inside the code

[controller.py](safeops/controller.py) connects the interface to services. [safety.py](safeops/safety.py) builds and validates consent-bound plans; [operations.py](safeops/operations.py) executes and verifies them. [monitoring.py](safeops/monitoring.py), [storage.py](safeops/storage.py) and the [GUI](safeops/gui/main_window.py) handle inspection and presentation.

## License

PolyForm Noncommercial 1.0.0. See [LICENSE](LICENSE). Dependencies retain their own licenses.

Copyright Abhinav007 (Dlyzly-ops007) (2026)
