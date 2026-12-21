<p align="center">
  <img src="WatchX_Logo.png" alt="WatchX logo" width="108">
</p>

<h1 align="center">WatchX</h1>
<p align="center"><strong>Search vehicle sightings across recorded video and live cameras.</strong></p>
<p align="center">
  <a href="https://github.com/jeevanreddy744/WatchX/actions/workflows/watchx-checks.yml?query=branch%3Awatchx-ci-checks"><img src="https://github.com/jeevanreddy744/WatchX/actions/workflows/watchx-checks.yml/badge.svg?branch=watchx-ci-checks" alt="WatchX checks"></a>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&amp;logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/Windows-x64-1463A5" alt="Windows x64">
  <img src="https://img.shields.io/badge/2.0-development-087F72" alt="2.0 development build">
</p>
<p align="center">
  <a href="#quick-start">Quick start</a> · <a href="#review-a-sighting">Investigation workflow</a> · <a href="#how-it-works">Architecture</a> · <a href="#development">Development</a> · <a href="#validation">Validation</a>
</p>

WatchX is a desktop application for reviewing authorized traffic footage. It detects vehicles, reads number plates across multiple frames and saves searchable records with vehicle and plate images. An investigator can look up a plate, inspect the original crops and compare sightings across cameras without replaying every recording.

> **Version 2.0 is a development build.** The Windows package is available through [GitHub Actions](https://github.com/jeevanreddy744/WatchX/actions/workflows/watchx-checks.yml?query=branch%3Awatchx-ci-checks). The v1.0 release on the repository homepage contains the earlier MVP.

| Investigation dashboard | Visual evidence |
| :---: | :---: |
| [![Searchable vehicle detection records](screenshots/Investigation%20Dashboard.png)](screenshots/Investigation%20Dashboard.png) | [![Selected vehicle and plate images](screenshots/Visual%20Evidence%20%20selected%20vehicle.png)](screenshots/Visual%20Evidence%20%20selected%20vehicle.png) |

*Screenshots from the original MVP. The 2.0 build adds an Operations console and persistent history. [Browse the gallery](screenshots/).*

## Quick start

### Windows x64

1. Sign in to GitHub and open [WatchX checks](https://github.com/jeevanreddy744/WatchX/actions/workflows/watchx-checks.yml?query=branch%3Awatchx-ci-checks). Select a successful **push** run on `watchx-ci-checks` that includes the Windows job.
2. Under **Artifacts**, download **WatchX-Windows-x64**. Extract both ZIP layers to a writable folder. Keep the bundled runtime, scripts and model files together.
3. Run **WatchX.exe**. On first launch, create a local administrator with a 2–32 character ID and a unique password of at least 12 characters.
4. Open **Operations** to manage cameras or choose **Video File** in the launcher to analyze a recording.

The package includes Python. The first OCR session needs internet access to download recognition weights. Builds are unsigned, and Actions artifacts expire after 14 days. If a download has expired, use a newer successful build or [run from source](#development).

### Choose an input

| Source | Setup | Time shown in history |
| --- | --- | --- |
| Recorded video | Select an MP4, MOV, AVI or MKV file and click **Start Processing**. Enter the camera ID, location and recording start if known. | Estimated from the first frame’s local time and source frame rate. |
| Webcam | In **Cameras → Add**, enter a unique ID, location and device index. Start with `0` for an integrated camera. Select the row and click **Start**. | Local time when the computer received the frame. |
| RTSP camera | Set the device to `RTSP`. Select **Start** and enter the authorized stream URL in the masked prompt. | Local receipt time, which can differ from the camera clock. |

For recordings, use `YYYY-MM-DD HH:MM:SS` in the computer’s local time zone. Leave an unknown start time blank. The video offset remains available when the frame rate is valid. Variable frame rates may introduce drift.

## Review a sighting

1. **Find a record.** In **History & reports**, filter by an exact plate, camera ID or local date. Select **Apply** to see the results in time order. Records with unknown times appear last.
2. **Check the images.** Open **Evidence dashboard** and sign in separately. Search for the plate and double-click a row to compare the vehicle crop, plate image, frame number, OCR confidence and track history.
3. **Compare locations.** Filter by one plate and choose **Save sighting map**. The offline HTML report shows the sequence of camera observations and a printable table. Dashed lines indicate observation order. They do not establish the road travelled or prove that two sightings show the same vehicle.
4. **Export results.** Choose **CSV report** to save the filtered records. Open a saved HTML map in a browser to print it or save a PDF.

**Mapping tip.** Enter camera coordinates as decimal `latitude, longitude` before processing. For imported footage, match the saved camera ID and location exactly. WatchX snapshots coordinates when a session starts. Earlier records keep their original metadata. Sightings without a timestamp or coordinates appear only in the table.

### Live monitoring and alerts

- **Monitor** displays up to four independent camera feeds. Start with one and check memory use before adding more. Each feed loads its own models. Preview updates are capped at five per second, and the worker can skip frames under load.
- **Cameras** lets operators edit a stopped profile, remove it while preserving history or open its detection history. Failed connections retry with delays from one to 30 seconds. A reconnect starts a separate tracking session.
- **Alerts → Watch plate** adds a plate and review note. New matching records trigger a pending count and local bell while Operations is running. Check the images before marking a candidate reviewed. Existing history is not scanned retroactively.
- **Stop all** ends active feeds. Closing Operations hides the window while monitoring continues. Close the launcher and any separate evidence windows to end the session.

## How it works

~~~mermaid
flowchart TD
    A[Recorded video] --> C[OpenCV frame capture]
    B[Webcam or RTSP] --> C
    C --> D[YOLO11 vehicle detection and ByteTrack]
    D --> E[Plate detection and vehicle association]
    E --> F[Fast Plate OCR and multi-frame voting]
    F --> G[SQLite records and image crops]
    G --> H[Evidence dashboard]
    G --> I[Watchlist alerts]
    G --> J[History and sighting reports]
~~~

The detector recognizes cars, motorcycles, buses and trucks. WatchX associates each plate region with a tracked vehicle, normalizes likely character substitutions and combines repeated reads. The current validator accepts a subset of common 9–10 character Indian registration formats. A track ID is meaningful only within one session. Cross-camera search uses matching plate text.

| Component | Responsibility |
| --- | --- |
| [Desktop launcher](watchx_desktop.py) | File selection, processing controls and worker management |
| [Operations console](watchx_console.py) | Camera grid, account administration, alerts and reports |
| [Live capture](watchx_live.py) | Stream input, latest-frame buffering, retry logic and previews |
| [Detection pipeline](plate_ocr.py) | YOLO11, ByteTrack, plate detection, OCR voting and evidence capture |
| [Storage](watchx_store.py) | SQLite sessions, timestamps, legacy import and evidence paths |
| [Operations logic](watchx_ops.py) | Authentication, watchlist matching, audit events and exports |
| [Evidence dashboard](dashboard.py) | Search, confidence summaries, image review and track history |

## Access and data handling

| Role | Permissions |
| --- | --- |
| Viewer | Inspect camera profiles, alerts, history, reports on screen and evidence |
| Operator | Viewer permissions plus video processing, camera management, watchlists, alert review and exports |
| Admin | Operator permissions plus account creation, access changes and audit review |

Administrators manage users in **Accounts & audit**. Passwords are stored as individually salted PBKDF2 hashes. Five failed attempts lock that account for one minute. Provision the first administrator on a trusted computer before sharing access.

| Local path | Contents |
| --- | --- |
| `watchx_data/watchx.sqlite3` | Accounts, profiles, sessions, detections, watchlists, alerts and audit entries |
| `watchx_data/evidence/<session-id>/` | Vehicle and plate crops for one import or uninterrupted connection |
| `watchx_data/watchx_records.csv` | Optional legacy input, imported once and left intact |

**Upgrading from the MVP.** Close all WatchX processes, back up the entire `watchx_data` folder and copy it into the new installation before first launch. Preserve the legacy evidence directories. Confirm that older records and images open before retiring the previous installation.

> [!IMPORTANT]
> Use only footage and streams you have permission to process. Keep credentials, real footage, database files and exports out of Git. RTSP URLs are passed to local workers through their environment. Use trusted networks and restrict access to the computer. Local records and images are unencrypted, audit entries can be modified by someone with filesystem access, and there is no automatic deletion schedule. Always verify OCR candidates against source footage before taking action.

## Development

### Run from source on Windows

Install Git and Python 3.12 with Tk support. From PowerShell, run the following commands in a directory where you want to keep the project.

~~~powershell
git clone --branch watchx-ci-checks https://github.com/jeevanreddy744/WatchX.git
cd WatchX
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install ultralytics lap "fast-plate-ocr[onnx]==1.1.0" Pillow
.\.venv\Scripts\python.exe watchx_desktop.py
~~~

Keep `yolo11n.pt` and `license_plate_detector.pt` in the project root. Live RTSP capture requires an OpenCV build with FFmpeg support. The CPU installation above matches the Windows build workflow.

### Build and test

The [CI workflow](.github/workflows/watchx-checks.yml) compiles Python files, checks plate formatting and runs the test suite on Linux. On a successful branch push, [build_windows.ps1](build_windows.ps1) assembles the Windows x64 package and records installed versions in `versions.txt`. Use a clean Windows runner for packaging.

To run the application tests on Linux, install Tk, Xvfb and xauth with your system package manager. In a Python 3.12 virtual environment, run the following commands.

~~~bash
python -m pip install Pillow opencv-python-headless
xvfb-run -a python -m unittest discover -v
~~~

## Validation

| Check | Evidence and scope |
| --- | --- |
| Automated tests | [16 tests passed](https://github.com/jeevanreddy744/WatchX/actions/runs/50776904173/job/156693206298) on commit [befaa20](https://github.com/jeevanreddy744/WatchX/commit/befaa202f862a937ea5358e23db027ba188dbce5), including database migration, concurrent camera controls, role checks, alerts, mapping and exports. The pipeline tests use simulated model predictions. |
| Windows build | [The Windows job](https://github.com/jeevanreddy744/WatchX/actions/runs/50776904173/job/156693401151) launched the login screen and ran both detection models on a blank image. |
| Field evaluation | Plate accuracy, false alert rates, sustained four-camera throughput and performance on physical CCTV hardware remain unmeasured. |

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| A camera keeps retrying | Check the webcam index, camera permissions, network reachability and RTSP credentials. Stop and restart a stalled webcam driver. |
| A sighting has no map marker | Check that the camera had coordinates when the session began and that a recording time is available. |
| A visible plate produced no record | Review motion blur, plate size, lighting, registration format and the number of readable frames. A single read may not pass the voting threshold. |
| History looks empty after upgrading | Check the active installation’s `watchx_data` folder and clear the report filters. Restore only from a verified backup with the app closed. |

[Report a bug](https://github.com/jeevanreddy744/WatchX/issues/new) with the build commit, operating system and steps to reproduce. Use synthetic examples and remove private data from logs and screenshots.
