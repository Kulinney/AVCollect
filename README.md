# AVCollect

AVCollect is a Codex skill and automation script for organizing AV/JAV download directories into a structured media library. It normalizes noisy filenames, extracts standard work codes, groups videos by actor and title code, generates media-manager metadata, and builds supporting artwork folders.

AVCollect 是一个面向 Codex 的技能和自动化脚本，用于将 AV/JAV 下载目录整理为结构化媒体库。它可以标准化混乱文件名、提取标准作品番号、按演员和作品番号归档影片，并生成媒体管理器可用的元数据与图片资源。

## Features / 功能特性

- Code extraction and normalization: detects standard codes such as `SONE-525`, `DVEH-062`, and compact forms such as `DVEH062`.
- Filename cleanup: removes nonstandard suffixes and manual tags such as `HD`, `FHD`, `CH`, `C`, `AI`, and `uncensored` during matching and renaming.
- Actor/code library layout: moves videos into `<actor>/<CODE-123>/` folders.
- Loose video handling: wraps root-level video files into same-stem folders and processes loose videos inside existing actor folders.
- Multi-video splitting: separates multiple loose videos with different codes into independent title folders.
- Metadata generation: writes `.nfo` files and downloads cover art when online metadata is available.
- Artwork generation: creates `fanart`, `poster`, `thumb`, and `extrafanart` screenshots.
- Fanart indexing: copies all `*-fanart.jpg` files into a root-level index folder for quick browsing.
- Empty-folder cleanup: deletes folders that do not contain video files.
- Alias merging: merges duplicate actor folders, preserving the folder with more media items and removing empty alias folders.
- Large-library batching: supports batch processing for large directories and resumable workflows.
- Dry-run first: defaults to non-destructive planning and writes JSON logs for review before applying changes.

- 番号提取与标准化：识别 `SONE-525`、`DVEH-062` 等标准番号，也支持 `DVEH062` 这类紧凑写法。
- 文件名清理：在匹配和重命名逻辑中移除 `HD`、`FHD`、`CH`、`C`、`AI`、`uncensored` 等人工附加标记。
- 演员/番号目录结构：将影片移动到 `<演员>/<CODE-123>/` 结构中。
- 散落视频处理：支持根目录视频自动建立同名文件夹，也支持处理已完成演员目录中的单独视频文件。
- 多视频拆分：同一演员目录下多个不同番号的视频会拆分为独立作品文件夹。
- 元数据生成：在线元数据可用时生成 `.nfo` 文件并下载封面图。
- 图片资源生成：生成 `fanart`、`poster`、`thumb` 和 `extrafanart` 截图。
- Fanart 索引：将所有 `*-fanart.jpg` 复制到根目录索引文件夹，便于集中浏览。
- 空目录清理：删除不包含视频文件的空源目录。
- 演员别名合并：合并重复演员目录，保留作品数量更多的目录，并删除被合并后的空目录。
- 大目录批处理：支持分批处理大型媒体库，便于中断后继续执行。
- 默认 dry-run：默认只生成执行计划，不直接改动文件，并输出 JSON 日志供确认。

## Output Layout / 输出结构

```text
<library-root>/
  <actor>/
    CODE-123/
      CODE-123.mp4
      CODE-123.nfo
      CODE-123-fanart.jpg
      CODE-123-poster.jpg
      CODE-123-thumb.jpg
      extrafanart/
        extrafanart-1.jpg
        extrafanart-2.jpg
  索引/
    <actor>__CODE-123__CODE-123-fanart.jpg
```

## Usage / 使用方式

Run a dry-run first:

先执行 dry-run 查看计划：

```powershell
python scripts/jav_output_organizer.py --target "Y:\NDD" --log ".\dryrun.json"
```

Apply the planned organization:

确认计划后执行实际整理：

```powershell
python scripts/jav_output_organizer.py --target "Y:\NDD" --apply --log ".\apply.json"
```

Process loose root-level videos and build a fanart index:

处理根目录散落视频，并生成 fanart 索引：

```powershell
python scripts/jav_output_organizer.py --target "Y:\NDD" --wrap-root-files --fanart-index "索引" --apply
```

Process a large library in batches:

大型目录可分批处理：

```powershell
python scripts/jav_output_organizer.py --target "Y:\NDD" --batch-size 20 --batch-index 1 --apply
```

Merge actor aliases:

合并演员别名目录：

```powershell
python scripts/jav_output_organizer.py --target "Y:\NDD" --merge-alias "篠田優=篠田あゆみ=筱田优" --merge-only --apply
```

## Important Options / 主要参数

- `--target <path>`: target media library directory.
- `--apply`: execute the plan. Without this flag, the script only performs a dry-run.
- `--log <path>`: write a JSON execution log.
- `--screenshots <n>`: number of `extrafanart` screenshots to generate.
- `--wrap-root-files`: move root-level video files into same-stem folders before organizing.
- `--fanart-index [name]`: copy all `*-fanart.jpg` files into a root-level index folder.
- `--merge-alias "A=B=C"`: merge duplicate actor folders.
- `--merge-only`: only perform alias merges.
- `--batch-size <n>` and `--batch-index <n>`: process large libraries in batches.
- `--no-metadata`: skip online metadata lookup.

- `--target <path>`：目标媒体库目录。
- `--apply`：执行实际整理；不加该参数时仅 dry-run。
- `--log <path>`：写入 JSON 执行日志。
- `--screenshots <n>`：生成的 `extrafanart` 截图数量。
- `--wrap-root-files`：整理前将根目录视频移动到同名文件夹。
- `--fanart-index [name]`：将所有 `*-fanart.jpg` 复制到根目录索引文件夹。
- `--merge-alias "A=B=C"`：合并重复演员目录。
- `--merge-only`：仅执行演员别名合并。
- `--batch-size <n>` 与 `--batch-index <n>`：分批处理大型媒体库。
- `--no-metadata`：跳过在线元数据查询。

## Notes / 说明

AVCollect is designed for local media-library organization. It does not modify unmatched video folders when no standard code can be extracted; those items are reported in the JSON log for manual review.

AVCollect 主要用于本地媒体库整理。当目录或视频无法提取标准番号时，脚本不会强行移动或删除这些视频，而是将其记录为 `unmatched`，便于后续人工确认。
