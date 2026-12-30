# Keep Fitness (GPX & Summaries)

Offline Keep GPX & workout summaries with all GPS coordinates stripped locally

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Import folder**: `~/Documents/Oddot-Imports/keep-fitness/`

## Setup steps

![Keep Fitness (GPX & Summaries) setup workflow](../../GuideImages/keep-fitness/en.svg)

![Oddot setup screen](../../GuideImages/keep-fitness/ui-zh.png)

1. Export workout files · Export `.gpx` tracks or `.csv`/`.json`/`.jsonl` workout summaries from Keep or your sports watch, then double-click the kit helper to place them in `~/Documents/Oddot-Imports/keep-fitness/`.

2. Select the file or folder · Open Keep Fitness in Oddot and select your `.gpx`, `.csv`, `.json`, or `.jsonl` file (or the import folder).

3. Strip GPS & deduplicate locally · Click Connect and sync. Oddot computes GPX distance via in-memory Haversine and immediately discards every lat/lon coordinate, deduplicates strictly by `(local_date, duration_sec, workout_type)`, and leaves missing summary distances blank instead of fabricating estimates.

4. Review training trends · Check the imported workout count; enable "Use in Oddot" to review weekly mileage, duration, and heart-rate trends in Home chat.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/keep-fitness/` on open; accepts file/folder drag-and-drop; includes 1-click **Scan Downloads**; plus the bundled `.command` helper script (preview with `sample-keep-fitness.gpx`, `sample-keep-fitness.json`).

## Privacy & security

- Source type: 100% Official Local Export parser (standard GPX 1.0/1.1 XML and personal workout summaries). Requires zero Keep account login and zero network calls.
- Location privacy guarantee: Exact start/end lat/lon and raw GPS trackpoints are NEVER stored in output, logs, or snapshots, protecting your home and work addresses.
- Accuracy & non-medical notice: Missing distances in indoor summaries remain blank ("not recorded") and are never fabricated. Workout stats are for personal training review only and are not medical advice.
- Pause or disconnect anytime in details to remove locally indexed workouts.
