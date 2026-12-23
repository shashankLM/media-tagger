"""Exports: the current tag state in forms other tools read.

Tags are written by name, in tag-set order. A tag id the set does not know (from a log
merged in from someone else's set) is written as the raw id rather than dropped, so an
export never silently loses data.

Comments go last in a CSV row, all in one cell (``comments_cell``); JSON lists them.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from media_tagger.core.atomic import write_text_atomic
from media_tagger.core.media import MediaItem
from media_tagger.core.taglog import Comment
from media_tagger.core.workspace import Workspace

NO_TAGS_FOLDER = "_no tags"


class ExportError(ValueError):
    """An export that would harm the workspace it exports."""


_UNSAFE_IN_NAME = re.compile(r"[/\\\x00]+")


@dataclass(frozen=True, slots=True)
class Row:
    item: MediaItem
    tags: list[str]
    reviewed: bool
    comments: tuple[Comment, ...]


def rows(workspace: Workspace) -> list[Row]:
    order = {tag.id: i for i, tag in enumerate(workspace.tagset.tags)}
    names = {tag.id: tag.name for tag in workspace.tagset.tags}
    result = []
    for item in workspace.items:
        annotation = workspace.annotation(item.rel)
        ids = sorted(annotation.tags, key=lambda t: (order.get(t, len(order)), t))
        tags = [names.get(t, t) for t in ids]
        result.append(Row(item, tags, annotation.reviewed, annotation.comments))
    return result


def comments_cell(comments: Sequence[Comment]) -> str:
    """Comments as one CSV cell. Each starts with a line naming when and by whom,
    ``[<at> <by>]``, and runs to the next such line, so a comment may span lines."""
    return "\n".join(f"[{' '.join(filter(None, (c.at, c.by)))}]\n{c.text}" for c in comments)


def export_csv(workspace: Workspace, path: Path, *, one_hot: bool = False) -> int:
    """One row per file. ``one_hot`` writes a 0/1 column per tag instead of a ``tags`` list."""
    data = rows(workspace)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    if one_hot:
        known = [tag.name for tag in workspace.tagset.tags]
        unknown = sorted({tag for row in data for tag in row.tags} - set(known))
        columns = known + unknown
        writer.writerow(["path", "kind", "reviewed", *columns, "comments"])
        for row in data:
            present = set(row.tags)
            flags = [int(name in present) for name in columns]
            writer.writerow(
                [
                    row.item.rel,
                    row.item.kind.value,
                    int(row.reviewed),
                    *flags,
                    comments_cell(row.comments),
                ]
            )
    else:
        writer.writerow(["path", "kind", "reviewed", "tags", "comments"])
        for row in data:
            writer.writerow(
                [
                    row.item.rel,
                    row.item.kind.value,
                    int(row.reviewed),
                    ";".join(row.tags),
                    comments_cell(row.comments),
                ]
            )
    write_text_atomic(path, buffer.getvalue())
    return len(data)


def export_json(workspace: Workspace, path: Path) -> int:
    data = rows(workspace)
    document = {
        "root": str(workspace.root),
        "tagset": workspace.tagset.to_json(),
        "items": [
            {
                "path": row.item.rel,
                "kind": row.item.kind.value,
                "tags": row.tags,
                "reviewed": row.reviewed,
                "comments": [{"text": c.text, "by": c.by, "at": c.at} for c in row.comments],
            }
            for row in data
        ],
    }
    write_text_atomic(path, json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    return len(data)


def export_tag_folders(workspace: Workspace, out_dir: Path) -> int:
    """A folder per tag holding symlinks to its files, the class-folder layout trainers read.

    A file with several tags appears in several folders. Reviewed files with no tags go in
    ``_no tags``. Relative paths are kept, so equal names from different folders cannot
    collide. Returns the number of links made; existing links are replaced, but a real file
    in the way is left alone.

    Raises ``ExportError`` for a folder inside the workspace: its links would be scanned as
    more media the next time the folder is opened.
    """
    target = out_dir.resolve()
    if target == workspace.root or workspace.root in target.parents:
        raise ExportError(
            "Choose a folder outside the media folder, or the links would be "
            "listed as more files the next time it is opened."
        )
    made = 0
    for row in rows(workspace):
        folders = row.tags or ([NO_TAGS_FOLDER] if row.reviewed else [])
        for folder in folders:
            link = out_dir / _safe_folder_name(folder) / row.item.rel
            link.parent.mkdir(parents=True, exist_ok=True)
            if link.is_symlink():
                link.unlink()
            elif link.exists():
                continue
            link.symlink_to(row.item.path)
            made += 1
    return made


def _safe_folder_name(name: str) -> str:
    cleaned = _UNSAFE_IN_NAME.sub("_", name).strip().strip(".")
    return cleaned or "_"
