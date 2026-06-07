---
name: avcollect
description: Organize AV/JAV download folders into a structured actor/code media library. Use when the user wants to normalize noisy video filenames or folders, extract standard codes like SONE-525 or DVEH-062 from names such as dxxdom.com@DVEH062, remove nonstandard suffixes like HD/CH/C/uncensored, delete empty no-video folders, move videos into actor/code folders, merge actor aliases, and generate .nfo, cover images, extrafanart screenshots, and fanart indexes.
---

# AVCollect

## Workflow

Use the bundled script `scripts/jav_output_organizer.py`. It is designed for Windows paths and defaults to dry-run.

1. Inspect the target folder and any reference folder the user provides.
2. Run a dry-run first and read the generated JSON log.
3. Confirm the plan is sensible, especially delete actions and unmatched directories.
4. Run with `--apply` only after the dry-run is clean or the user explicitly asks to proceed.
5. Verify representative outputs and report remaining unmatched directories.

For large mixed roots, work in phases:

1. Merge known actor aliases with `--merge-alias ... --merge-only`.
2. Process the current remaining source folders in batches, normally `--batch-size 20 --batch-index 1`.
3. After each applied batch, run the next batch again with `--batch-index 1`; processed folders are removed from the remaining list, so using index 2 after applying index 1 can skip work.
4. Re-run known alias merges after batches that create English actor names.
5. Finish with a dry-run and a missing-`.nfo` scan.

Prefer the Codex bundled Python when system `python` is a Windows Store placeholder:

```powershell
& 'C:\Users\Kevin\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' '<skill-dir>\scripts\jav_output_organizer.py' --target '<download-folder>'
```

Apply:

```powershell
& 'C:\Users\Kevin\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' '<skill-dir>\scripts\jav_output_organizer.py' --target '<download-folder>' --apply
```

## Script Behavior

The script organizes folders into:

```text
<target>\<actor>\<CODE-123>\
  CODE-123.mp4
  CODE-123.nfo
  CODE-123-fanart.jpg
  CODE-123-poster.jpg
  CODE-123-thumb.jpg
  extrafanart\extrafanart-1.jpg ...
```

Core rules:

- Extract standard codes from noisy folder or video names, including compact forms such as `DVEH062 -> DVEH-062`.
- Remove human-added suffixes from search/rename logic, including `HD`, `FHD`, `H265`, `CH`, `C`, `AI`, and `uncensored`.
- Prefer actor names already present after the code in the folder name, e.g. `sone-525-<actor> -> <actor>\SONE-525`.
- If no local actor name exists, try `javdatabase.com` metadata; if metadata is unavailable, use `_UnknownActor`.
- Delete folders that contain no video files.
- Do not delete folders with videos when no standard code can be extracted; mark them `unmatched` in the log.
- Delete unrelated extra videos in a movie folder when they do not match the extracted code, such as advertising clips.
- Skip `organized` at the target root because it may contain unrelated archives.
- Skip already organized actor folders on repeat runs when child code folders contain `.nfo` files.
- If a top-level actor folder contains multiple loose videos with different codes, split them into separate child code folders without deleting the other videos.
- If an already completed actor folder still has loose video files directly under the actor directory, process only those loose videos into child code folders and leave existing child code folders untouched.
- If a source folder contains several possible codes but video names do not confirm one, leave it `unmatched` rather than guessing.
- With `--wrap-root-files`, move root-level video files into same-stem folders before organizing, so loose files such as `IPZZ-734.mp4` can be processed like normal movie folders.
- With `--fanart-index`, copy every `*-fanart.jpg` under the library into a root index folder, defaulting to `索引`. The index folder is skipped by later organizer runs.
- If folder text after the code looks like quality/release notes or a long title, ignore it as an actor name and prefer metadata.

## Verification

After applying, check:

- The named examples requested by the user.
- Empty source folders are gone.
- `extrafanart` has the expected number of `.jpg` screenshots.
- A repeat dry-run only reports genuinely unmatched raw folders.

Useful checks:

```powershell
Get-ChildItem -LiteralPath '<download-folder>\<actor>\SONE-525' -Force
Get-ChildItem -LiteralPath '<download-folder>\<actor>\SONE-525\extrafanart' -Filter '*.jpg'
```

## Options

- `--target <path>`: folder to organize. Defaults to the original Windows download folder configured in the script.
- `--apply`: perform moves/deletes/downloads/screenshots. Omit for dry-run.
- `--no-metadata`: skip online lookup and rely on local names.
- `--screenshots <n>`: number of `extrafanart` screenshots. Defaults to `20`.
- `--log <path>`: write the JSON log to a specific path.
- `--merge-alias "Actor A=Actor B"`: merge two or more actor folders. The folder with more movie/video count is kept; smaller folders are moved into it and then deleted if empty. Repeat this option for multiple alias groups.
- `--merge-only`: perform alias merges only; skip new movie organization.
- `--batch-size <n>`: limit work to the first `n` current source folders after skipping completed actor folders.
- `--batch-index <n>`: select a 1-based batch in the current source-folder list. For iterative apply runs, prefer `--batch-index 1` each time.
- `--wrap-root-files`: move top-level video files into new same-name folders before organizing them.
- `--fanart-index [name]`: copy all movie fanart images into a root-level index folder. If no name is supplied, use `索引`.

The script uses `ffmpeg` if available for screenshots. If `ffmpeg` is missing, directory organization still works.
