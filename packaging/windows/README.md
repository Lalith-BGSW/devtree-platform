# Devtree Platform for Windows

## Run the application

1. Extract the entire ZIP into a local folder. Do not run it inside the ZIP.
2. Double-click `DevtreePlatform.exe`. Keep the `_internal` folder beside it.
3. Your browser opens the local application. Keep the console window open.
4. Press Ctrl+C in the console to stop the application. Closing the browser alone does not stop it.

No Python, Node.js or npm installation is required on the recipient's PC.
The server listens only on `127.0.0.1`, normally port 8765. If that port is in
use, another available port is selected and printed in the console.
Do not expose this single-user application to a network.

## User data and optional AI

Uploads, confirmed schemas, cache and rotating logs are stored under
`%LOCALAPPDATA%\DevtreePlatform`, not inside the application folder.
Restarting the application can recover uploaded workbooks from that directory.
Treat uploads and logs as potentially confidential. Deleting the application
folder does not delete this user data.

AI is optional. No real credentials or customer workbooks are included.
To configure AI, copy `.env.example` in the user-data directory to `.env`,
then enter your own approved gateway settings and credentials there.
Environment variables take precedence. Restart the application after changing
settings. Corporate network/proxy and CA requirements still apply. The local
proxy at `127.0.0.1:3128` is not bundled; configure a proxy available on the
recipient's computer instead. Do not share a populated `.env`.

Deterministic generation works without gateway access. Fetching kernel
references requires network access; documented offline formatting fallbacks
still apply. Optional embedding-based retrieval is not included in this package.
`dtc` is not bundled: install an approved copy on PATH if compiler checks are
required. Without it, a successful generation is not a compiler validation.

For startup errors, run the EXE from PowerShell to retain the error output.
Logs after server startup are in the user-data `logs` directory.
Builds are unsigned; follow corporate software approval rules. Do not bypass
security controls if the application is blocked.

## Command-line options

```powershell
.\DevtreePlatform.exe --no-browser
.\DevtreePlatform.exe --port 9000
.\DevtreePlatform.exe --data-dir "C:\Users\YourName\DevtreeData"
```

`DEVTREE_DATA_DIR` can also override the user-data location.

## Build from source

Build on Windows using the target Python architecture. Install the backend
requirements in `backend/.venv`, and run `npm ci` in `frontend` first.
Then, from the project root:

```powershell
.\packaging\windows\build.ps1
```

The script installs PyInstaller into the backend virtual environment, builds
the frontend, tests runtime paths, creates the folder-based EXE, runs an
HTTP smoke test using only fabricated workbook data, and creates
`dist/windows/DevtreePlatform-windows.zip` only after that test passes.
It does not bundle backend/data, input, samples, .cache, real .env files or
customer test fixtures. Runtime profiles and reference templates are included;
review these application resources before distribution outside the team.

To reuse the existing frontend build and installed packaging dependencies:

```powershell
.\packaging\windows\build.ps1 -SkipInstall -SkipFrontendBuild
```

The automated smoke test exercises the actual EXE from an unrelated working
directory: static assets, API health, port collision handling, upload/build,
generation/download, USB/Ethernet/SPI/UART/I2C engines and restart recovery.
Before release, also test the browser UI and shutdown on an approved Windows
machine without Python or Node.js, and test AI with the recipient's network
and credentials. A local smoke test does not replace that clean-machine test.