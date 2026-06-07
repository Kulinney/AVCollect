#!/usr/bin/env python3
r"""
Organize downloaded JAV files into a JAV-OUTPUT-like layout:

    <target>\<actor>\<CODE-123>\
        CODE-123.mp4
        CODE-123.nfo
        CODE-123-fanart.jpg
        CODE-123-poster.jpg
        CODE-123-thumb.jpg
        extrafanart\extrafanart-1.jpg ...

The script defaults to dry-run. Add --apply to move/delete/download/generate.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable


VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".wmv", ".mov", ".m4v", ".ts", ".m2ts"}
SKIP_ROOT_NAMES = {"organized", "索引", "_fanart_index"}
UNKNOWN_ACTOR = "_UnknownActor"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
DEFAULT_TARGET = "E:\\" + "\u8fc5\u96f7\u4e0b\u8f7d"


@dataclass
class MovieMetadata:
    code: str
    title: str = ""
    actors: list[str] = field(default_factory=list)
    release_date: str = ""
    year: str = ""
    runtime: str = ""
    studio: str = ""
    director: str = ""
    genres: list[str] = field(default_factory=list)
    plot: str = ""
    cover_url: str = ""
    website: str = ""


@dataclass
class Action:
    source_dir: str
    code: str = ""
    actor: str = ""
    destination_dir: str = ""
    videos: list[str] = field(default_factory=list)
    junk_videos: list[str] = field(default_factory=list)
    planned: list[str] = field(default_factory=list)
    status: str = "planned"
    reason: str = ""
    sweep_source: bool = True
    remove_source: bool = True


@dataclass
class MergeAction:
    aliases: list[str]
    keep_dir: str = ""
    remove_dirs: list[str] = field(default_factory=list)
    planned: list[str] = field(default_factory=list)
    status: str = "planned"
    reason: str = ""


@dataclass
class WrapAction:
    source_file: str
    destination_dir: str = ""
    destination_file: str = ""
    status: str = "planned"
    reason: str = ""


@dataclass
class FanartIndexAction:
    source_file: str
    destination_file: str
    status: str = "planned"
    reason: str = ""


def safe_name(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip()
    return name.rstrip(".") or UNKNOWN_ACTOR


def normalize_code(text: str) -> str | None:
    """Extract CODE-123 from noisy names like dxxdom.com@DVEH062 or SONE495C."""
    stem = str(text)
    for ext in VIDEO_EXTS:
        if stem.lower().endswith(ext):
            stem = stem[: -len(ext)]
            break
    stem = urllib.parse.unquote(stem)
    stem = re.sub(r"(?i)\b(uncensored|leak|fhd|uhd|hd|h265|hevc|x264|x265|ch|ai)\b", " ", stem)
    stem = stem.replace("_", "-")

    candidates: list[tuple[int, str]] = []
    pattern = r"(?i)(?<![A-Z0-9])([0-9]*[A-Z](?:[A-Z0-9]*?[A-Z])?)[-\s]?0*(\d{2,5})(?:CH|C)?(?![A-Z0-9])"
    for m in re.finditer(pattern, stem):
        prefix = m.group(1).upper()
        number = m.group(2)
        if prefix in {"HD", "FHD", "H", "HTTP", "COM", "WWW"} or re.fullmatch(r"\d{4}", prefix):
            continue
        candidates.append((m.start(), f"{prefix}-{number.zfill(3) if len(number) < 3 else number}"))

    if not candidates:
        return None

    # Prefer the last candidate because site prefixes often appear before '@'.
    return sorted(candidates, key=lambda x: x[0])[-1][1]


def actor_from_folder(folder_name: str, code: str) -> str | None:
    pattern = re.compile(re.escape(code).replace("\\-", r"[-_]?"), re.IGNORECASE)
    tail = pattern.sub("", folder_name, count=1)
    tail = re.sub(r"^[\s._@\-]+|[\s._@\-]+$", "", tail)
    tail = re.sub(r"(?i)\b(uncensored|fhd|uhd|hd|h265|hevc|x264|x265|ch|ai)\b", "", tail)
    tail = re.sub(r"^[\s._@\-]+|[\s._@\-]+$", "", tail)
    if re.search(r"(?i)(1080p|2160p|4k|6k|2k|3k|無損|无损|壓制|压制|完整|完整版)", tail):
        return None
    if len(tail) > 28 and re.search(r"[\s　～~、。・]", tail):
        return None
    if not tail or re.fullmatch(r"[A-Za-z0-9._@\- ]+", tail):
        return None
    return safe_name(tail)


def video_files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTS]


def request_text(url: str, timeout: int = 20) -> str | None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", "ignore")
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def strip_tags(value: str) -> str:
    value = re.sub(r"<script\b.*?</script>", "", value, flags=re.I | re.S)
    value = re.sub(r"<style\b.*?</style>", "", value, flags=re.I | re.S)
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", html.unescape(value)).strip()


def find_meta_content(page: str, prop: str) -> str:
    m = re.search(rf'<meta\s+(?:property|name)=["\']{re.escape(prop)}["\']\s+content=["\']([^"\']+)["\']', page, re.I)
    return html.unescape(m.group(1)).strip() if m else ""


def values_after_label(page: str, label: str) -> list[str]:
    m = re.search(rf"<b>\s*{re.escape(label)}\s*:\s*</b>(.*?)(?:</p>|<p\b)", page, re.I | re.S)
    if not m:
        return []
    block = m.group(1)
    links = re.findall(r"<a\b[^>]*>(.*?)</a>", block, re.I | re.S)
    values = [strip_tags(x) for x in links if strip_tags(x)]
    if values:
        return values
    raw = strip_tags(block)
    return [raw] if raw else []


def fetch_javdatabase(code: str) -> MovieMetadata | None:
    slug = code.lower()
    url = f"https://www.javdatabase.com/movies/{slug}/"
    page = request_text(url)
    if not page:
        return None

    title = ""
    title_match = re.search(r"<title>(.*?)</title>", page, re.I | re.S)
    if title_match:
        title = strip_tags(title_match.group(1)).replace(" - JAV Database", "")
    if not title:
        title = find_meta_content(page, "og:title")

    meta = MovieMetadata(code=code, title=title, website=url)
    meta.cover_url = find_meta_content(page, "og:image") or find_meta_content(page, "twitter:image")
    meta.release_date = next(iter(values_after_label(page, "Release Date")), "")
    meta.year = meta.release_date[:4] if re.match(r"\d{4}", meta.release_date) else ""
    meta.runtime = next(iter(values_after_label(page, "Runtime")), "")
    meta.studio = next(iter(values_after_label(page, "Studio")), "")
    meta.director = next(iter(values_after_label(page, "Director")), "")
    meta.genres = values_after_label(page, "Genre(s)")
    meta.actors = values_after_label(page, "Idol(s)/Actress(es)")
    plot_match = re.search(r'<p class="[^"]*lead[^"]*"[^>]*>(.*?)</p>', page, re.I | re.S)
    if plot_match:
        meta.plot = strip_tags(plot_match.group(1))
    return meta


def write_nfo(path: Path, meta: MovieMetadata, actor: str) -> None:
    movie = ET.Element("movie")
    values = {
        "title": meta.title or meta.code,
        "originaltitle": meta.title or meta.code,
        "sorttitle": meta.title or meta.code,
        "customrating": "JP-18+",
        "mpaa": "JP-18+",
        "studio": meta.studio,
        "year": meta.year,
        "outline": meta.plot,
        "plot": meta.plot,
        "runtime": meta.runtime,
        "director": meta.director,
        "poster": f"{meta.code}-poster.jpg",
        "thumb": f"{meta.code}-thumb.jpg",
        "fanart": f"{meta.code}-fanart.jpg",
        "maker": meta.studio,
        "num": meta.code,
        "premiered": meta.release_date,
        "releasedate": meta.release_date,
        "release": meta.release_date,
        "cover": meta.cover_url,
        "website": meta.website,
    }
    for key, value in values.items():
        ET.SubElement(movie, key).text = value or ""
    actor_names = [actor] if actor != UNKNOWN_ACTOR else []
    for name in meta.actors:
        if name not in actor_names:
            actor_names.append(name)
    for name in actor_names:
        actor_el = ET.SubElement(movie, "actor")
        ET.SubElement(actor_el, "name").text = name
    for genre in meta.genres:
        ET.SubElement(movie, "tag").text = genre
        ET.SubElement(movie, "genre").text = genre
    tree = ET.ElementTree(movie)
    ET.indent(tree, space="  ")
    tree.write(path, encoding="utf-8", xml_declaration=True)


def download_file(url: str, dest: Path) -> bool:
    if not url:
        return False
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp, dest.open("wb") as fh:
            shutil.copyfileobj(resp, fh)
        return dest.stat().st_size > 0
    except (urllib.error.URLError, TimeoutError, OSError):
        if dest.exists():
            dest.unlink(missing_ok=True)
        return False


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def make_extrafanart(video: Path, dest_dir: Path, count: int, dry_run: bool) -> list[str]:
    planned = []
    extrafanart = dest_dir / "extrafanart"
    existing = list(extrafanart.glob("extrafanart-*.jpg")) if extrafanart.exists() else []
    if existing:
        return planned
    planned.append(f"generate {count} screenshots in {extrafanart}")
    if dry_run or not ffmpeg_available():
        return planned
    extrafanart.mkdir(parents=True, exist_ok=True)
    for index in range(1, count + 1):
        out = extrafanart / f"extrafanart-{index}.jpg"
        # Pick evenly spaced timestamps without probing duration. ffmpeg accepts percentage
        # poorly, so use a safe increasing offset; failures are ignored per image.
        timestamp = 60 * index
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(timestamp), "-i", str(video), "-frames:v", "1", "-q:v", "3", str(out)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if not out.exists() or out.stat().st_size == 0:
            out.unlink(missing_ok=True)
    return planned


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    for i in range(2, 1000):
        candidate = path.with_name(f"{stem}-{i}{suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Cannot find unique path for {path}")


def movie_count(root: Path) -> int:
    if not root.exists() or not root.is_dir():
        return 0
    code_dirs = [p for p in root.iterdir() if p.is_dir() and normalize_code(p.name)]
    if code_dirs:
        return len(code_dirs)
    return len(video_files(root))


def is_completed_actor_dir(path: Path) -> bool:
    if normalize_code(path.name):
        return False
    try:
        items = list(path.iterdir())
    except OSError:
        return False
    if any(p.is_file() and p.suffix.lower() in VIDEO_EXTS for p in items):
        return False
    children = [p for p in items if p.is_dir()]
    code_children = [p for p in children if normalize_code(p.name)]
    if not code_children:
        return False
    return any(any(p.glob("*.nfo")) or bool(video_files(p)) for p in code_children)


def move_tree_contents(src: Path, dest: Path, dry_run: bool, planned: list[str]) -> None:
    for item in list(src.iterdir()) if src.exists() else []:
        target = dest / item.name
        planned.append(f"move {item} to {target}")
        if dry_run:
            continue
        if item.is_dir() and target.exists() and target.is_dir():
            move_tree_contents(item, target, dry_run=False, planned=planned)
            if item.exists() and not any(item.iterdir()):
                item.rmdir()
        else:
            dest.mkdir(parents=True, exist_ok=True)
            shutil.move(str(item), str(unique_path(target)))


def parse_alias_group(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"[=,|]", value) if part.strip()]


def plan_wrap_root_files(target_root: Path) -> list[WrapAction]:
    actions: list[WrapAction] = []
    for item in sorted(target_root.iterdir(), key=lambda p: p.name.lower()):
        if not item.is_file() or item.suffix.lower() not in VIDEO_EXTS:
            continue
        folder = target_root / safe_name(item.stem)
        actions.append(WrapAction(source_file=str(item), destination_dir=str(folder), destination_file=str(folder / item.name)))
    return actions


def apply_wrap_action(action: WrapAction, dry_run: bool) -> None:
    src = Path(action.source_file)
    dest_dir = Path(action.destination_dir)
    dest_file = Path(action.destination_file)
    if not src.exists():
        action.status = "skipped"
        action.reason = "source file no longer exists"
        return
    if dry_run:
        return
    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(unique_path(dest_file)))


def plan_fanart_index(target_root: Path, index_name: str) -> list[FanartIndexAction]:
    index_dir = target_root / safe_name(index_name)
    actions: list[FanartIndexAction] = []
    for fanart in sorted(target_root.rglob("*-fanart.jpg"), key=lambda p: str(p).lower()):
        try:
            fanart.relative_to(index_dir)
            continue
        except ValueError:
            pass
        if not fanart.is_file():
            continue
        try:
            rel = fanart.relative_to(target_root)
        except ValueError:
            rel = fanart
        parts = [safe_name(part) for part in rel.parts[:-1]]
        filename = "__".join([*parts, fanart.name]) if parts else fanart.name
        actions.append(FanartIndexAction(source_file=str(fanart), destination_file=str(index_dir / filename)))
    return actions


def apply_fanart_index_action(action: FanartIndexAction, dry_run: bool) -> None:
    src = Path(action.source_file)
    dest = Path(action.destination_file)
    if not src.exists():
        action.status = "skipped"
        action.reason = "source fanart no longer exists"
        return
    if dry_run:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        try:
            if dest.stat().st_size == src.stat().st_size:
                action.status = "skipped"
                action.reason = "index copy already exists"
                return
        except OSError:
            pass
        dest = unique_path(dest)
        action.destination_file = str(dest)
    shutil.copy2(src, dest)


def plan_merge_alias(target_root: Path, aliases: list[str], dry_run: bool) -> MergeAction:
    action = MergeAction(aliases=aliases)
    existing = [target_root / name for name in aliases if (target_root / name).exists() and (target_root / name).is_dir()]
    missing = [name for name in aliases if not (target_root / name).exists()]
    if len(existing) < 2:
        action.status = "skipped"
        action.reason = f"need at least two existing alias folders; missing={missing}"
        return action

    keep = sorted(existing, key=lambda p: (movie_count(p), p.name), reverse=True)[0]
    action.keep_dir = str(keep)
    losers = [p for p in existing if p != keep]
    action.remove_dirs = [str(p) for p in losers]
    for loser in losers:
        move_tree_contents(loser, keep, dry_run=dry_run, planned=action.planned)
        action.planned.append(f"delete empty alias folder {loser}")
        if not dry_run and loser.exists():
            if any(loser.iterdir()):
                action.status = "partial"
                action.reason = f"alias folder not empty after move: {loser}"
            else:
                loser.rmdir()
    return action


def plan_directory(
    src: Path,
    target_root: Path,
    metadata: bool,
    forced_code: str | None = None,
    forced_videos: list[Path] | None = None,
    forced_actor: str | None = None,
    sweep_source: bool = True,
    remove_source: bool = True,
) -> Action:
    all_videos = forced_videos if forced_videos is not None else video_files(src)
    action = Action(source_dir=str(src))
    action.sweep_source = sweep_source
    action.remove_source = remove_source
    if not all_videos:
        action.status = "delete-no-video"
        action.reason = "folder has no video files"
        action.planned.append(f"delete folder {src}")
        return action

    folder_code = forced_code or normalize_code(src.name)
    video_codes = [normalize_code(v.name) for v in all_videos if normalize_code(v.name)]
    code = folder_code or next(iter(video_codes), None)
    if not code:
        action.videos = [str(v) for v in all_videos]
        action.status = "unmatched"
        action.reason = "no standard code found"
        return action
    possible_codes = re.findall(r"(?i)(?:[0-9]*[A-Z](?:[A-Z0-9]*?[A-Z])?)[-\s]?0*\d{2,5}", src.name)
    if folder_code and len(set(possible_codes)) > 1 and code not in video_codes:
        action.videos = [str(v) for v in all_videos]
        action.status = "unmatched"
        action.reason = "folder contains multiple possible codes but video names do not confirm one"
        return action

    matching_videos = [v for v in all_videos if normalize_code(v.name) == code]
    if not matching_videos:
        matching_videos = all_videos
    junk_videos = [v for v in all_videos if v not in matching_videos]

    action.code = code
    action.videos = [str(v) for v in matching_videos]
    action.junk_videos = [str(v) for v in junk_videos]
    actor = safe_name(forced_actor) if forced_actor else actor_from_folder(src.name, code)
    meta = fetch_javdatabase(code) if metadata else None
    if not actor and meta and meta.actors:
        actor = safe_name(meta.actors[0])
    actor = actor or UNKNOWN_ACTOR
    action.actor = actor
    action.destination_dir = str(target_root / actor / code)
    for junk in junk_videos:
        action.planned.append(f"delete unrelated video {junk}")
    return action


def apply_action(action: Action, dry_run: bool, metadata: bool, screenshots: int) -> None:
    src = Path(action.source_dir)
    if action.status == "delete-no-video":
        if not dry_run and src.exists():
            shutil.rmtree(src)
        return
    if action.status == "unmatched":
        return

    dest = Path(action.destination_dir)
    videos = [Path(v) for v in action.videos]
    action.planned.append(f"create {dest}")
    action.planned.append(f"move source files from {src} to {dest}")
    if dry_run:
        return

    dest.mkdir(parents=True, exist_ok=True)
    moved_videos: list[Path] = []
    for index, video in enumerate(videos, start=1):
        suffix = video.suffix.lower()
        video_name = f"{action.code}{suffix}" if len(videos) == 1 else f"{action.code}-cd{index}{suffix}"
        target = unique_path(dest / video_name)
        shutil.move(str(video), str(target))
        moved_videos.append(target)

    for junk in action.junk_videos:
        junk_path = Path(junk)
        if junk_path.exists():
            junk_path.unlink()

    if action.sweep_source:
        for item in list(src.iterdir()) if src.exists() else []:
            if item.resolve() == dest.resolve():
                continue
            if item.name.lower() == "thumbs.db":
                item.unlink(missing_ok=True)
                continue
            if item.is_file() and item.suffix.lower() in VIDEO_EXTS:
                item.unlink(missing_ok=True)
                continue
            shutil.move(str(item), str(unique_path(dest / item.name)))
    dest_inside_src = False
    try:
        dest.resolve().relative_to(src.resolve())
        dest_inside_src = True
    except ValueError:
        dest_inside_src = False
    if src.exists() and action.remove_source and not dest_inside_src:
        shutil.rmtree(src)

    meta = fetch_javdatabase(action.code) if metadata else None
    if not meta:
        meta = MovieMetadata(code=action.code, title=action.code)
    write_nfo(dest / f"{action.code}.nfo", meta, action.actor)
    if meta.cover_url:
        fanart = dest / f"{action.code}-fanart.jpg"
        if download_file(meta.cover_url, fanart):
            shutil.copy2(fanart, dest / f"{action.code}-thumb.jpg")
            shutil.copy2(fanart, dest / f"{action.code}-poster.jpg")
    if moved_videos and screenshots > 0:
        make_extrafanart(moved_videos[0], dest, screenshots, dry_run=False)


def plan_source(src: Path, target: Path, metadata: bool) -> list[Action]:
    folder_code = normalize_code(src.name)
    try:
        direct_videos = [p for p in src.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
        code_children = [p for p in src.iterdir() if p.is_dir() and normalize_code(p.name)]
    except OSError:
        direct_videos = []
        code_children = []
    grouped: dict[str, list[Path]] = {}
    for video in direct_videos:
        code = normalize_code(video.name)
        if code:
            grouped.setdefault(code, []).append(video)
    if not folder_code and code_children and direct_videos:
        actions = [
            plan_directory(
                src,
                target,
                metadata=metadata,
                forced_code=code,
                forced_videos=videos,
                forced_actor=src.name,
                sweep_source=False,
                remove_source=False,
            )
            for code, videos in sorted(grouped.items())
        ]
        unmatched_videos = [video for video in direct_videos if not normalize_code(video.name)]
        actions.extend(
            plan_directory(
                src,
                target,
                metadata=metadata,
                forced_videos=[video],
                forced_actor=src.name,
                sweep_source=False,
                remove_source=False,
            )
            for video in unmatched_videos
        )
        return actions
    if not folder_code and len(grouped) > 1:
        return [
            plan_directory(
                src,
                target,
                metadata=metadata,
                forced_code=code,
                forced_videos=videos,
                forced_actor=src.name,
                sweep_source=False,
                remove_source=False,
            )
            for code, videos in sorted(grouped.items())
        ]
    return [plan_directory(src, target, metadata=metadata)]


def iter_source_dirs(target: Path) -> Iterable[Path]:
    for child in sorted(target.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir():
            continue
        if child.name.lower() in SKIP_ROOT_NAMES:
            continue
        if is_completed_actor_dir(child):
            continue
        yield child


def main() -> int:
    parser = argparse.ArgumentParser(description="Organize JAV folders into actor/code folders.")
    parser.add_argument("--target", default=DEFAULT_TARGET, help="folder to organize")
    parser.add_argument("--apply", action="store_true", help="actually move/delete files; default is dry-run")
    parser.add_argument("--no-metadata", action="store_true", help="skip online metadata lookup")
    parser.add_argument("--screenshots", type=int, default=20, help="extrafanart screenshot count")
    parser.add_argument("--log", default="", help="log JSON path")
    parser.add_argument("--merge-alias", action="append", default=[], help="alias group to merge, e.g. 'Actor A=Actor B'")
    parser.add_argument("--merge-only", action="store_true", help="only perform alias merges; skip new movie organization")
    parser.add_argument("--batch-size", type=int, default=0, help="process at most this many source folders")
    parser.add_argument("--batch-index", type=int, default=1, help="1-based batch index when --batch-size is set")
    parser.add_argument("--wrap-root-files", action="store_true", help="move root-level video files into same-stem folders before organizing")
    parser.add_argument("--fanart-index", nargs="?", const="索引", default="", help="copy all *-fanart.jpg files into an index folder; optional folder name defaults to 索引")
    args = parser.parse_args()

    target = Path(args.target)
    if not target.exists():
        print(f"Target does not exist: {target}", file=sys.stderr)
        return 2

    dry_run = not args.apply
    wrap_actions = plan_wrap_root_files(target) if args.wrap_root_files else []
    for action in wrap_actions:
        apply_wrap_action(action, dry_run=dry_run)

    merge_actions = [
        plan_merge_alias(target, parse_alias_group(group), dry_run=dry_run)
        for group in args.merge_alias
        if parse_alias_group(group)
    ]

    source_dirs = list(iter_source_dirs(target))
    total_source_dirs = len(source_dirs)
    batch = None
    if args.batch_size > 0:
        if args.batch_index < 1:
            print("--batch-index must be >= 1", file=sys.stderr)
            return 2
        start = (args.batch_index - 1) * args.batch_size
        end = start + args.batch_size
        batch = {
            "index": args.batch_index,
            "size": args.batch_size,
            "start": start,
            "end": min(end, total_source_dirs),
            "total_source_dirs": total_source_dirs,
            "total_batches": (total_source_dirs + args.batch_size - 1) // args.batch_size,
        }
        source_dirs = source_dirs[start:end]

    actions: list[Action] = []
    if not args.merge_only:
        for src in source_dirs:
            actions.extend(plan_source(src, target, metadata=not args.no_metadata))
    for action in actions:
        apply_action(action, dry_run=dry_run, metadata=not args.no_metadata, screenshots=args.screenshots)

    fanart_index_actions = plan_fanart_index(target, args.fanart_index) if args.fanart_index else []
    for action in fanart_index_actions:
        apply_fanart_index_action(action, dry_run=dry_run)

    stamp = time.strftime("%Y%m%d-%H%M%S")
    log_path = Path(args.log) if args.log else Path.cwd() / f"jav_output_organizer-{stamp}.json"
    payload = {
        "target": str(target),
        "dry_run": dry_run,
        "metadata": not args.no_metadata,
        "screenshots": args.screenshots,
        "merge_only": args.merge_only,
        "batch": batch,
        "wrap_actions": [asdict(a) for a in wrap_actions],
        "merge_actions": [asdict(a) for a in merge_actions],
        "actions": [asdict(a) for a in actions],
        "fanart_index_actions": [asdict(a) for a in fanart_index_actions],
    }
    log_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    counts: dict[str, int] = {}
    for action in actions:
        counts[action.status] = counts.get(action.status, 0) + 1
    merge_counts: dict[str, int] = {}
    for action in merge_actions:
        merge_counts[action.status] = merge_counts.get(action.status, 0) + 1
    wrap_counts: dict[str, int] = {}
    for action in wrap_actions:
        wrap_counts[action.status] = wrap_counts.get(action.status, 0) + 1
    fanart_index_counts: dict[str, int] = {}
    for action in fanart_index_actions:
        fanart_index_counts[action.status] = fanart_index_counts.get(action.status, 0) + 1
    print(json.dumps({"dry_run": dry_run, "counts": counts, "merge_counts": merge_counts, "wrap_counts": wrap_counts, "fanart_index_counts": fanart_index_counts, "batch": batch, "log": str(log_path)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
