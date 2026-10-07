"""mark stored experience/project bullets with "• "

Data only. Before this, the resume parser (and versions written before
the marked form existed) stored bullets as bare lines. Reading them back
glued any bullet without closing punctuation onto the one before it.
Rewrites every stored description into the marked form
app.core.resume_text.join_bullets produces.

Self-contained on purpose (no app imports): a migration must keep doing
exactly what it did when it ran, whatever the app code becomes later.

Revision ID: a1e5c7d93f60
Revises: f7c2e8a9d104
Create Date: 2026-10-07 00:00:00.000000

"""
import json
import re
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a1e5c7d93f60'
down_revision: Union[str, None] = 'f7c2e8a9d104'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MARK = "• "
_GLYPH_RE = re.compile(r"^[•◦▪‣●○■\-*–—]+\s*")
_SENTENCE_END = (".", "!", "?", ":", ";")


def _strip(line: str) -> str:
    return _GLYPH_RE.sub("", line.strip()).strip()


def _split_glyph_aware(lines: list[str]) -> list[str]:
    """resume_text.split_bullets as of this revision: a glyph starts a new
    bullet; a bare line continues the previous one unless it ended a
    sentence."""
    bullets: list[str] = []
    for line in lines:
        starts_new = bool(_GLYPH_RE.match(line))
        text = _strip(line)
        if not text:
            continue
        if bullets and not starts_new and not bullets[-1].endswith(_SENTENCE_END):
            bullets[-1] = f"{bullets[-1]} {text}"
        else:
            bullets.append(text)
    return bullets


def mark_bullets(text, lines_are_bullets: bool):
    """Marked form of a description block.

    Text that carries glyphs keeps today's glyph-aware reading (raw parsed
    PDF text, or already-marked text, which is therefore unchanged).
    Glyph-less text is one bullet per line when every writer of that field
    put one bullet per line (`lines_are_bullets`), else today's reading."""
    if not isinstance(text, str):
        return text
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return None
    if lines_are_bullets and not any(_GLYPH_RE.match(line) for line in lines):
        bullets = [_strip(line) for line in lines]
    else:
        bullets = _split_glyph_aware(lines)
    bullets = [b for b in bullets if b]
    return "\n".join(MARK + b for b in bullets) if bullets else None


def mark_project(project, body_lines_are_bullets: bool):
    if not isinstance(project, str):
        return project
    title, _, body = project.partition("\n")
    title = _strip(title)
    marked = mark_bullets(body, body_lines_are_bullets)
    return f"{title}\n{marked}" if marked else title


def mark_profile(profile, project_lines_are_bullets: bool):
    """A copy of a structured profile with experience descriptions and
    project bodies marked. Anything not shaped as expected is left as is."""
    if not isinstance(profile, dict):
        return profile
    out = dict(profile)
    experience = profile.get("experience")
    if isinstance(experience, list):
        out["experience"] = [
            {**entry, "description": mark_bullets(entry.get("description"), True)} if isinstance(entry, dict) else entry
            for entry in experience
        ]
    projects = profile.get("projects")
    if isinstance(projects, list):
        out["projects"] = [mark_project(p, project_lines_are_bullets) for p in projects]
    return out


def _load(value):
    if value is None or isinstance(value, dict):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def _rewrite(table: str, columns: dict[str, bool]) -> None:
    """columns: JSON column -> whether its project bodies are one bullet per
    line. Reads and writes raw JSON text so no type adapter can reformat
    unrelated keys."""
    bind = op.get_bind()
    names = ", ".join(columns)
    rows = bind.execute(sa.text(f"SELECT id, {names} FROM {table}")).mappings().all()
    for row in rows:
        updates = {}
        for column, project_lines in columns.items():
            original = _load(row[column])
            if not isinstance(original, dict):
                continue
            marked = mark_profile(original, project_lines)
            if marked != original:
                updates[column] = json.dumps(marked)
        if updates:
            assignments = ", ".join(f"{c} = :{c}" for c in updates)
            bind.execute(sa.text(f"UPDATE {table} SET {assignments} WHERE id = :id"), {**updates, "id": row["id"]})


def upgrade() -> None:
    # Uploaded resumes: project bodies are raw parser text (may be hard-wrapped).
    _rewrite("resumes", {"structured_profile": False})
    # Versions: everything in them was written by the app, one bullet per line.
    _rewrite("resume_versions", {"structured_profile": True, "generated_profile": True})


def downgrade() -> None:
    # Nothing to undo: code from before this revision reads the marked form
    # exactly as it reads its own (a glyph always starts a new bullet).
    pass
