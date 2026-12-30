# WatchX

**Search vehicle sightings in recorded traffic video.** WatchX turns an authorized recording into a searchable history of vehicle tracks, plate readings and image crops. Reviewers can check the source frame before relying on a match.

[Development build and setup](https://github.com/jeevanreddy744/WatchX/tree/watchx-ci-checks) · [Windows V1 release](https://github.com/jeevanreddy744/WatchX/releases/tag/v1.0.0) · [Test workflow](https://github.com/jeevanreddy744/WatchX/actions/workflows/watchx-checks.yml)

![WatchX investigation dashboard](screenshots/Investigation%20Dashboard.png)

## Try the workflow

1. Open the desktop launcher and select a short video you have permission to use.
2. Process the clip. YOLO detects vehicles, ByteTrack groups observations across frames, and OCR reads plate crops.
3. Open the dashboard and search for a plate. Compare the result with the [vehicle and plate images](screenshots/Visual%20Evidence%20%20selected%20vehicle.png).

## Choose a build

| Build | Storage | Scope |
| --- | --- | --- |
| V1 on main | CSV | Recorded video, plate search and visual review |
| [Development branch](https://github.com/jeevanreddy744/WatchX/tree/watchx-ci-checks) | SQLite | Session history, camera inputs, alerts and CSV reports |

## Evaluate the results

Test a daylight clip and a low-light clip with manually transcribed plates. Record missed vehicles, incorrect characters and duplicate tracks separately. A plate match is a candidate for review. It cannot establish driver identity or prove a route.

Keep footage, exports and camera credentials local. The development branch includes [storage tests](https://github.com/jeevanreddy744/WatchX/blob/watchx-ci-checks/test_watchx_store.py) and [report tests](https://github.com/jeevanreddy744/WatchX/blob/watchx-ci-checks/test_operations.py).
