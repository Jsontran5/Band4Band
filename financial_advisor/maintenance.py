"""Private Markdown maintenance. No database, network or caller-selected file paths."""
from contextlib import contextmanager
from datetime import date, timedelta
from difflib import unified_diff
from hashlib import sha256
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from pydantic import BaseModel, ConfigDict, Field

CHECKPOINT = "Reviewed account list"
META = re.compile(r"As of (\d{4}-\d\d-\d\d) \| Review every (\d+) days \| Source ([^|\n]+?)(?: \| Target (\d{4}-\d\d-\d\d))?")


class ProfileError(ValueError):
    pass


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    section: str = Field(min_length=1, max_length=120)
    text: str | None = Field(default=None, max_length=6000)
    days: int | None = Field(default=None, ge=1, le=3660)
    source: str | None = Field(default=None, max_length=500)
    as_of: str | None = None
    target: str | None = None
    retire: bool = False


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: str
    changes: list[Change] = Field(default_factory=list, max_length=50)
    ledger: str | None = None


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def read_private(path):
    if path.is_symlink() or path.resolve() != path or (path.exists() and
            (not path.is_file() or path.stat().st_nlink != 1)):
        raise ProfileError("Expected a regular private file in the toolkit directory.")
    return path.read_text(encoding="utf-8-sig") if path.exists() else ""


def sections(text):
    parts = re.split(r"^## ", text, flags=re.MULTILINE)
    notes = {}
    for part in parts[1:]:
        heading, _, body = part.partition("\n")
        if not heading.strip() or heading.strip() in notes:
            raise ProfileError("Profile contains duplicate or missing section titles.")
        notes[heading.strip()] = body.strip()
    return parts[0].rstrip(), notes


def review(text, today):
    lines = ["## Profile review", f"Revision {digest(text)}"]
    for heading, body in sections(text)[1].items():
        match = META.fullmatch(body.partition("\n")[0])
        if not match:
            lines.append(f"- {heading}: review needed (no verification date)")
            continue
        stamp, days, _, target = match.groups()
        due = date.fromisoformat(stamp) + timedelta(days=int(days))
        if due <= today or date.fromisoformat(stamp) > today:
            lines.append(f"- {heading}: review due {due}")
        if target and date.fromisoformat(target) <= today:
            lines.append(f"- {heading}: target reached {target}. Confirm status.")
    if len(lines) == 2:
        lines.append("No scheduled reviews due." if text else "No private profile provided.")
    return lines


def edit(text, request, today, ledger=None):
    if request.revision != digest(text):
        raise ProfileError("Profile changed. Review it again before updating.")
    intro, notes = sections(text)
    seen = set()
    for change in request.changes:
        key = change.section
        if (key != key.strip() or not key.isprintable() or key.startswith("#") or
                key.casefold() == CHECKPOINT.casefold() or key.casefold() in seen):
            raise ProfileError("Invalid, duplicate or reserved section.")
        seen.add(key.casefold())
        if change.retire:
            if key not in notes or change.model_fields_set != {"section", "retire"}:
                raise ProfileError("Retire one existing section by exact name.")
            del notes[key]
            continue
        if key not in notes and any(k.casefold() == key.casefold() for k in notes):
            raise ProfileError("Use the existing section's exact spelling.")
        body = (change.text or "").strip()
        source = (change.source or "").strip()
        if not body or re.search(r"(?m)^#", body) or any(not c.isprintable() and c != "\n" for c in body):
            raise ProfileError("Supply plain text or bullet lines without headings.")
        if not source or "|" in source or not source.isprintable() or not change.days:
            raise ProfileError("Supply a source and review interval.")
        stamp = date.fromisoformat(change.as_of) if change.as_of else today
        if stamp > today:
            raise ProfileError("A verification date cannot be in the future.")
        old_meta = META.fullmatch(notes.get(key, "").partition("\n")[0])
        target = change.target
        if "target" not in change.model_fields_set and old_meta:
            target = old_meta.group(4)
        meta = f"As of {stamp} | Review every {change.days} days | Source {source}"
        if target:
            meta += f" | Target {date.fromisoformat(target)}"
        notes[key] = f"{meta}\n\n{body}"
    if request.ledger is not None:
        if not ledger or request.ledger != digest(ledger):
            raise ProfileError("The account list changed or is missing. Run refresh again.")
        notes[CHECKPOINT] = f"As of {today} | Review every 30 days | Source Local ledger\n\n{ledger}"
    if not request.changes and request.ledger is None:
        raise ProfileError("No changes supplied.")
    return "\n\n".join([intro or "# Private financial profile"] +
                        [f"## {k}\n\n{v}" for k, v in notes.items()]) + "\n"


def difference(before, after):
    return "\n".join(unified_diff(before.splitlines(), after.splitlines(),
                                  fromfile="previous", tofile="proposed", n=0, lineterm=""))


def replace_private(path, text):
    stream = NamedTemporaryFile(dir=path.parent, prefix=path.name+".", delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            stream.write(text.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def writing(profile):
    lock = profile.with_suffix(".md.lock")
    try:
        file = lock.open("x")
    except FileExistsError:
        raise ProfileError("An update lock exists. Check for an interrupted update.") from None
    try:
        yield
    finally:
        file.close()
        lock.unlink()


def save(profile, before, after, today):
    """Record changes first so an interruption cannot discard the previous values."""
    history = profile.with_name("PROFILE_HISTORY.md")
    if profile.name != "PROFILE.md" or not difference(before, after):
        raise ProfileError("Unexpected profile name or nothing changed.")
    with writing(profile):
        if read_private(profile) != before:
            raise ProfileError("Profile changed before saving. Review again.")
        previous = read_private(history)
        log = previous.rstrip() or "# Private profile history"
        log += f"\n\n## {today} | {digest(before)[:12]} to {digest(after)[:12]}\n\n"
        log += f"~~~~diff\n{difference(before, after)}\n~~~~\n"
        replace_private(history, log)
        try:
            replace_private(profile, after)
        except BaseException:
            if previous:
                replace_private(history, previous)
            else:
                history.unlink()
            raise
