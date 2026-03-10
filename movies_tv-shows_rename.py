import re
import os
import sys
import argparse
from pathlib import Path

# ---------------------------------------------------------------------------
# Article / prefix reordering
# ---------------------------------------------------------------------------
ARTICLES = {"the", "a", "an"}

def reorder_article(title: str) -> str:
    """
    Move a leading article to the front if the title ends with ', The' etc.
    Example: 'Dark Knight, The' → 'The Dark Knight'
    Also normalises 'The.' or 'A.' at the START (already correct, leave alone).
    """
    # Pattern: "Some Title, The" → "The Some Title"
    match = re.match(r'^(.+),\s+(The|A|An)$', title, re.IGNORECASE)
    if match:
        return f"{match.group(2).capitalize()} {match.group(1)}"
    return title


# ---------------------------------------------------------------------------
# Roman numeral helpers (for multi-part detection)
# ---------------------------------------------------------------------------
ROMAN = re.compile(
    r'^(M{0,4}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3}))$',
    re.IGNORECASE
)

def is_roman(s: str) -> bool:
    return bool(s) and bool(ROMAN.match(s))


# ---------------------------------------------------------------------------
# Title case with smart exceptions
# ---------------------------------------------------------------------------
LOWERCASE_WORDS = {
    "a", "an", "the", "and", "but", "or", "nor", "for", "so", "yet",
    "at", "by", "in", "of", "on", "to", "up", "as", "is", "it"
}

def smart_title_case(title: str) -> str:
    words = title.split()
    result = []
    for i, word in enumerate(words):
        # Always capitalise first/last word or words not in the exception list
        if i == 0 or i == len(words) - 1 or word.lower() not in LOWERCASE_WORDS:
            # Preserve all-caps abbreviations (e.g. II, IV) and roman numerals
            if is_roman(word) or word.isupper():
                result.append(word.upper())
            else:
                result.append(word.capitalize())
        else:
            result.append(word.lower())
    return " ".join(result)


# ---------------------------------------------------------------------------
# Core formatter
# ---------------------------------------------------------------------------
# Technical noise tokens to strip before guessing the title boundary
NOISE_TOKENS = re.compile(
    r'\b('
    r'2160p|1080p|1080i|720p|480p|4K|UHD|HD|SD'
    r'|BluRay|Blu-Ray|BDRip|BRRip|DVDRip|DVD|HDTV|WEB-DL|WEBRip|AMZN|NF|HULU|DSNP'
    r'|REMUX|REPACK|PROPER|EXTENDED|THEATRICAL|UNRATED|DC|DIRECTORS\.CUT'
    r'|x264|x265|HEVC|AVC|H\.264|H\.265|XviD|DivX'
    r'|DTS|DTS-HD|MA|TrueHD|Atmos|AAC|AC3|EAC3|DD5\.1|DD\+|FLAC|MP3|PCM'
    r'|HDR|HDR10|HDR10\+|DV|DoVi|SDR'
    r'|MULTI|DUAL|DUBBED|SUBBED|SUBS|iNTERNAL'
    r')\b',
    re.IGNORECASE
)

# Matches a 4-digit year in range 1900–2099
YEAR_RE = re.compile(r'(19|20)\d{2}')

# Matches a TV episode marker: S01E01, S01E01E02, S01, E01
EPISODE_RE = re.compile(r'S\d{2}(E\d{2})+|S\d{2}(?!E)|E\d{2}', re.IGNORECASE)

# Part markers: Part.1, Part.II, Part.One, Pt.2 …
PART_RE = re.compile(
    r'\b(Part|Pt)\.?([\dIVXivx]+|One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten)\b',
    re.IGNORECASE
)


def _split_on_noise(raw: str) -> tuple[str, str | None]:
    """
    Find the earliest position where technical noise begins and split there.
    Returns (title_part, year_or_None).
    """
    tokens = raw.replace('.', ' ').replace('-', ' - ').split()
    cutoff = len(tokens)
    found_year = None

    for i, tok in enumerate(tokens):
        clean = tok.strip('-')
        if YEAR_RE.fullmatch(clean):
            found_year = clean
            cutoff = i
            break
        if NOISE_TOKENS.fullmatch(clean):
            cutoff = i
            break
        if EPISODE_RE.fullmatch(clean):
            cutoff = i
            break

    return " ".join(tokens[:cutoff]), found_year


def format_media_name(filename: str, *, reorder_articles: bool = True,
                      apply_title_case: bool = True) -> str:
    """
    Convert a scene-style filename into a human-readable movie or TV title.

    Parameters
    ----------
    filename        Raw filename (with or without extension).
    reorder_articles  Move trailing ', The' to the front.
    apply_title_case  Apply smart title casing.

    Returns
    -------
    Formatted title string.
    """
    # Strip file extension if present
    stem = Path(filename).stem

    # ---- TV episode path -----------------------------------------------
    ep_match = EPISODE_RE.search(stem, re.IGNORECASE)
    if ep_match:
        ep_token = ep_match.group(0).upper()
        title_raw = stem[:ep_match.start()].replace('.', ' ').strip(' .-')
        remainder = stem[ep_match.end():].replace('.', ' ').strip(' .-')

        # Check for episode title after the SxxExx block
        # Heuristic: if what follows isn't pure noise, treat it as ep title
        ep_title_part, _ = _split_on_noise(remainder)
        ep_title = ep_title_part.strip() if ep_title_part else None

        title = smart_title_case(title_raw) if apply_title_case else title_raw
        if reorder_articles:
            title = reorder_article(title)

        result = f"{title} {ep_token}"
        if ep_title:
            ep_title_fmt = smart_title_case(ep_title) if apply_title_case else ep_title
            result += f' – "{ep_title_fmt}"'
        return result

    # ---- Movie path ----------------------------------------------------
    title_raw, year = _split_on_noise(stem)

    # Preserve Part markers inside the title
    part_match = PART_RE.search(title_raw)
    part_str = None
    if part_match:
        part_str = part_match.group(0).replace('.', ' ')
        # normalise roman numerals to uppercase
        part_str = re.sub(r'\b([IVXivx]+)\b', lambda m: m.group(0).upper(), part_str)

    title = smart_title_case(title_raw) if apply_title_case else title_raw
    if reorder_articles:
        title = reorder_article(title)

    return f"{title} ({year})" if year else title


# ---------------------------------------------------------------------------
# Batch processing
# ---------------------------------------------------------------------------
VIDEO_EXTENSIONS = {'.mkv', '.mp4', '.avi', '.m4v', '.mov', '.ts', '.wmv'}

# Folder names that should never be renamed — add your own here.
# Matching is case-insensitive against the exact folder name (not the full path).
DEFAULT_EXCLUDED_FOLDERS: set[str] = {
    "movies-radarr",
    "tv-sonarr",
    "other",
    "extras",
    "featurettes",
    "behind the scenes",
    "interviews",
    "scenes",
    "shorts",
    "trailers",
    "sample",
    ".recycle",
    "@eadir",          # Synology
}

def _safe_rename(src: Path, dst: Path) -> str:
    """Rename src → dst, returning a status string."""
    if src == dst:
        return "unchanged"
    if dst.exists():
        return f"⚠  skipped — already exists: {dst.name}"
    src.rename(dst)
    return "✓  renamed"


def batch_format(directory: str | Path, *,
                 extensions: set[str] = VIDEO_EXTENSIONS,
                 rename_files: bool = False,
                 recursive: bool = False,
                 exclude: set[str] | None = None) -> list[tuple[Path, str]]:
    """
    Scan *directory* for media files (and optionally sub-folders that look
    like scene-style release folders) and print proposed/applied renames.

    Parameters
    ----------
    directory     Root path to scan.
    extensions    File extensions considered as media files.
    rename_files  If True, physically rename files and folders; otherwise
                  only preview the changes.
    recursive     If True, also walk sub-directories.
    exclude       Additional folder names to skip (merged with
                  DEFAULT_EXCLUDED_FOLDERS). Case-insensitive.

    Returns
    -------
    List of (original_path, new_name) tuples for everything that would change.
    """
    directory = Path(directory).resolve()
    if not directory.is_dir():
        print(f"Error: '{directory}' is not a directory.", file=sys.stderr)
        sys.exit(1)

    # Collect files (and folders if recursive)
    if recursive:
        all_paths = list(directory.rglob("*"))
    else:
        all_paths = list(directory.iterdir())

    media_files  = sorted(p for p in all_paths if p.is_file()  and p.suffix.lower() in extensions)
    skip = DEFAULT_EXCLUDED_FOLDERS | {s.lower() for s in (exclude or set())}
    scene_dirs   = sorted(
        p for p in all_paths
        if p.is_dir() and p != directory and p.name.lower() not in skip
    )

    results: list[tuple[Path, str]] = []
    changes = 0

    mode_label = "LIVE RENAME" if rename_files else "DRY RUN — preview only"
    print(f"\n  📂  {directory}")
    print(f"  Mode : {mode_label}")
    print(f"  Files: {len(media_files)}  |  Folders: {len(scene_dirs)}")

    # ---- Files -----------------------------------------------------------
    if media_files:
        print(f"\n  {'── FILES ':─<60}")
        for f in media_files:
            new_title = format_media_name(f.name)
            new_name  = f"{new_title}{f.suffix}"
            new_path  = f.parent / new_name
            results.append((f, new_name))

            arrow = "→" if f.name != new_name else "="
            print(f"  {f.name}")
            print(f"  {arrow}  {new_name}")
            if rename_files and f.name != new_name:
                status = _safe_rename(f, new_path)
                print(f"     {status}")
                changes += 1
            print()

    # ---- Folders ---------------------------------------------------------
    if scene_dirs:
        print(f"\n  {'── FOLDERS ':─<60}")
        for d in scene_dirs:
            new_title = format_media_name(d.name)
            new_path  = d.parent / new_title
            results.append((d, new_title))

            arrow = "→" if d.name != new_title else "="
            print(f"  {d.name}")
            print(f"  {arrow}  {new_title}")
            if rename_files and d.name != new_title:
                status = _safe_rename(d, new_path)
                print(f"     {status}")
                changes += 1
            print()

    # ---- Summary ---------------------------------------------------------
    print("─" * 62)
    if rename_files:
        print(f"  {changes} item(s) renamed.")
    else:
        needs_rename = sum(1 for p, n in results if p.name != n)
        print(f"  {needs_rename} item(s) would be renamed.  Run with --rename to apply.")

    return results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="format_media_name",
        description=(
            "Preview or apply human-readable renames for scene-style media "
            "filenames and folder names."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
examples:
  # Preview renames in /mnt/movies  (safe — nothing is changed)
  python format_media_name.py /mnt/movies

  # Also walk sub-folders
  python format_media_name.py /mnt/movies --recursive

  # Actually rename files and folders
  python format_media_name.py /mnt/movies --rename

  # Rename a single file (pass a file path instead of a directory)
  python format_media_name.py "The.Dark.Knight.2008.1080p.BluRay.mkv" --rename

  # Skip specific sub-folders on top of the built-in exclusion list
  python format_media_name.py /mnt/movies --exclude extras behind-the-scenes
        """,
    )
    p.add_argument(
        "path",
        help="Directory to scan, or a single filename to format.",
    )
    p.add_argument(
        "--rename",
        action="store_true",
        default=False,
        help="Apply renames (default: dry-run preview only).",
    )
    p.add_argument(
        "--recursive", "-r",
        action="store_true",
        default=False,
        help="Also process sub-directories.",
    )
    p.add_argument(
        "--ext",
        metavar="EXT",
        nargs="+",
        default=None,
        help=(
            "Extra file extensions to include, e.g. --ext .wmv .divx  "
            "(defaults: .mkv .mp4 .avi .m4v .mov .ts .wmv)"
        ),
    )
    p.add_argument(
        "--exclude",
        metavar="FOLDER",
        nargs="+",
        default=None,
        help=(
            "Additional folder names to skip, e.g. --exclude extras behind-the-scenes  "
            "(always skips: movies-radarr, tv-sonarr, other, extras, …)"
        ),
    )
    return p


if __name__ == "__main__":
    parser = _build_parser()
    args   = parser.parse_args()
    target = Path(args.path)

    # Single filename passed (not a real path on disk) → just print the result
    if not target.exists():
        print(format_media_name(args.path))
        sys.exit(0)

    # Single file on disk
    if target.is_file():
        new_title = format_media_name(target.name)
        new_name  = f"{new_title}{target.suffix}"
        print(f"\n  {target.name}")
        print(f"  →  {new_name}")
        if args.rename and target.name != new_name:
            status = _safe_rename(target, target.parent / new_name)
            print(f"     {status}")
        elif not args.rename:
            print("\n  Run with --rename to apply.")
        sys.exit(0)

    # Directory
    extensions = VIDEO_EXTENSIONS.copy()
    if args.ext:
        extensions |= {e if e.startswith('.') else f'.{e}' for e in args.ext}

    extra_excludes = set(args.exclude) if args.exclude else set()

    batch_format(
        target,
        extensions=extensions,
        rename_files=args.rename,
        recursive=args.recursive,
        exclude=extra_excludes,
    )
