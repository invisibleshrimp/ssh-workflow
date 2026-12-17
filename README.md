# SSH Workflow

Run the same SSH checks across multiple servers, see which ones need attention, and open a terminal on any result. SSH Workflow combines a terminal, an SFTP client, and reusable workbooks in one Windows x64 executable.

**[Download SSHWorkflow.exe](https://github.com/invisibleshrimp/ssh-workflow/releases/latest/download/SSHWorkflow.exe)** · [Latest release](https://github.com/invisibleshrimp/ssh-workflow/releases/latest) · [English guide](guide/en.md) · [Swedish guide](guide/sv.md)

[![Disk usage results for six demo servers, with two mismatches and the selected server’s output](docs/screenshots/results.png)](docs/screenshots/results.png)

## Why use SSH Workflow?

Imagine checking disk space on ten servers every Monday. Save `df -h` in a workbook once, assign the servers, and review the target list before running it. Each server gets a result row. Double-click a row to investigate in a terminal, or export the whole run as CSV.

- **Repeat routine checks.** Group commands and notes into workbooks. Define what the output should contain to catch unexpected results even when a command exits successfully.
- **Turn scripts into forms.** Build quick actions with text fields, dates, dropdowns, and generated passwords. Review the script and selected servers before running it.
- **Work through jump servers.** Reuse an SSH sign-in across terminal tabs, checks, and file transfers. Download selected logs as a single ZIP, created locally.

## Screenshots

These screenshots show the Windows app with fictional servers and simulated command output. Select any image to enlarge it.

| [![Daily health checks workbook with six selected servers and four commands](docs/screenshots/workbooks.png)](docs/screenshots/workbooks.png) | [![Terminal investigating disk usage and Nginx logs on web-02](docs/screenshots/terminal.png)](docs/screenshots/terminal.png) | [![Quick action form for searching service logs by date, severity and line count](docs/screenshots/actions.png)](docs/screenshots/actions.png) |
| --- | --- | --- |
| **Workbooks** · Choose servers and preview each check. | **Terminal** · Investigate why a disk is nearly full. | **Quick actions** · Search logs using a reusable form. |

## Get started

1. Download **SSHWorkflow.exe** and double-click it. The app includes the SSH client and offline guide. You only need Python if you want to build from source.
2. If the interface opens in Swedish, click the gear in the sidebar. Choose **Allmänt → Språk → English**, click **Spara**, and restart.
3. Under **Servers**, click **+** and enter the host address, port, username, and sign-in details for a server you can access. Choose **Test connection**, verify the host key fingerprint with your administrator, and click **Save**.
4. Double-click the profile to open a terminal, or try the workbook example below.

### Run your first check

On a Unix server, `df -h` reports disk usage. Start with one test server.

1. Choose **Workbooks → +**, name the workbook **Disk space**, and enter `df -h` in the first command cell.
2. Set **Classification** to **Read** and click **Save**.
3. Select your test server and the cell. Choose **Run selected cell**, review the destination, and confirm.
4. Open **Results** and select the row to read the output. Use **Assign servers…** to save the targets for next time.

> Review scripts before running them, especially imported workbooks and quick actions. Classification labels are set manually and do not limit what a command can do.

## Learn more

Press **F1** in the main window or click **?** beside the gear to search the illustrated guide offline. **Ctrl+Shift+P** opens the command palette.

| I want to… | Read |
| --- | --- |
| Connect through a jump server | [Sign-in and jump servers](guide/en.md#sign-in-and-jump-servers) |
| Collect logs from a remote folder | [Download files and ZIPs](guide/en.md#download-files-and-zips) |
| Build a form for a script | [Quick actions](guide/en.md#build-a-quick-action) |
| Check output and investigate failures | [Expectations and tests](guide/en.md#expectations-and-tests) · [Troubleshooting](guide/en.md#troubleshooting) |
| Move profiles to another computer | [Settings and migration](guide/en.md#settings-and-migration) |
| Look up shortcuts, storage locations, or limitations | [Application reference](REFERENCE.md) |

## Build and test

On Windows, install Python 3.10 or later with Tkinter. Run these commands from the repository root.

```powershell
python -m pip install PyInstaller==6.22.3 paramiko==5.1.0 pyte==0.8.2 pillow==13.0.0
python tests\run_all.py
.\Bygg.ps1
```

Tests use isolated profiles, simulated SSH sessions, and a local SFTP test server. Some tests briefly open application windows. The build writes `dist\SSHWorkflow.exe`. If Windows locks the previous executable, close the app and build again. Your profile data stays in place.

Each push to `main` triggers a Windows x64 build. The three most recent automated builds are available under [Releases](https://github.com/invisibleshrimp/ssh-workflow/releases).

## Font license

[JetBrains Mono](src/fonts) is © The JetBrains Mono Project Authors and is distributed under the [SIL Open Font License 1.1](src/fonts/JetBrainsMono-OFL.txt).
