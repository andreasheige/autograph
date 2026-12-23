from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from src.core.projects import is_excluded
from src.core.usage import Usage


MAX_EVENT_CONTENT = 1600
MAX_UNIT_EVIDENCE = 6000
MAX_DAILY_WORK_UNITS = 20
DESKTOP_SOURCES = {"codexdesktop", "claudedesktop"}
MAX_SESSION_WORK_UNITS = 5
SESSION_GAP_THRESHOLD = timedelta(hours=1)
# Longer pauses between a session's messages don't count as time spent in it.
ACTIVE_GAP_THRESHOLD = timedelta(minutes=15)
COMMIT_ASSOCIATION_WINDOW = timedelta(hours=4)


@dataclass(frozen=True)
class Commit:
    id: str
    title: str
    project: str
    timestamp: datetime


@dataclass
class WorkUnit:
    date: str
    project: str
    source: str
    session_id: str
    start: datetime
    end: datetime
    events: List[Dict[str, str]] = field(default_factory=list)
    commits: List[Commit] = field(default_factory=list)

    @property
    def score(self) -> Tuple[int, int]:
        unique_messages = {event["content"] for event in self.events}
        return len(unique_messages), len(self.events)

    def prompt(self) -> str:
        evidence = []
        length = 0
        for event in self.events:
            line = (
                f"[{event['timestamp']}] {event['source']} "
                f"{event['role']}: {event['content']}"
            )
            if evidence and length + len(line) > MAX_UNIT_EVIDENCE:
                break
            evidence.append(line)
            length += len(line)

        commits = "\n".join(
            f"- {commit.id}: {commit.title}" for commit in self.commits
        ) or "None associated"
        return (
            f"Project: {self.project}\n"
            f"Session source: {self.source}\n"
            f"Session ID: {self.session_id}\n"
            f"Time range: {self.start.isoformat()} to {self.end.isoformat()}\n\n"
            f"Associated commits:\n{commits}\n\n"
            f"Evidence:\n" + "\n".join(evidence)
        )


def _normalize_content(content: object) -> Optional[str]:
    if not isinstance(content, str):
        return None
    normalized = re.sub(r"\s+", " ", content).strip()
    if len(normalized) < 4:
        return None
    return normalized[:MAX_EVENT_CONTENT]


def project_name(repository: Path, groups: Iterable[Path] = ()) -> str:
    """A repository's project: its group folder's name, else its own."""
    for group in groups:
        if repository != group and group in repository.parents:
            return group.name
    return repository.name


def project_roots(repositories: Iterable[Path], groups: Iterable[Path] = ()) -> List[Path]:
    """Folders a session's cwd is matched against: a grouped repository is
    replaced by its group, so work in the group folder itself counts too."""
    groups = list(groups)
    roots: List[Path] = []
    for repository in repositories:
        name = project_name(repository, groups)
        root = next((group for group in groups if group.name == name), repository)
        if root not in roots:
            roots.append(root)
    return roots


def _project_for_cwd(cwd: object, repositories: Iterable[Path]) -> str:
    if not isinstance(cwd, str) or not cwd.strip():
        return "unassigned"
    try:
        cwd_path = Path(cwd).expanduser().resolve()
    except OSError:
        return "unassigned"

    for repository in repositories:
        try:
            cwd_path.relative_to(repository)
            return repository.name
        except ValueError:
            continue
    return "unassigned"


def _cwd_excluded(cwd: object, excluded: Iterable[Path]) -> bool:
    if not excluded or not isinstance(cwd, str) or not cwd.strip():
        return False
    try:
        return is_excluded(Path(cwd).expanduser().resolve(), excluded)
    except OSError:
        return False


def normalize_events(
    events: Iterable[Dict[str, object]],
    repositories: Iterable[Path],
    parse_timestamp,
    excluded: Iterable[Path] = (),
) -> List[Dict[str, object]]:
    """Retain unique, human-authored session messages with useful context.

    Events whose cwd lies in an excluded folder are dropped, not unassigned.
    """
    repositories = list(repositories)
    excluded = list(excluded)
    normalized_events = []
    seen = set()
    for event in events:
        if _cwd_excluded(event.get("cwd"), excluded):
            continue
        timestamp = parse_timestamp(event.get("timestamp"))
        content = _normalize_content(event.get("content"))
        if timestamp is None or content is None:
            continue
        role = str(event.get("role") or "unknown").lower()
        if role in {"tool", "system"}:
            continue
        source = str(event.get("source") or "unknown")
        session_id = str(event.get("session_id") or "unknown-session")
        project = _project_for_cwd(event.get("cwd"), repositories)
        deduplication_key = (
            source,
            session_id,
            role,
            sha256(content.encode("utf-8")).hexdigest(),
        )
        if deduplication_key in seen:
            continue
        seen.add(deduplication_key)
        normalized_events.append(
            {
                "timestamp": timestamp,
                "date": timestamp.date().isoformat(),
                "project": project,
                "source": source,
                "session_id": session_id,
                "role": role,
                "content": content,
            }
        )
    return sorted(normalized_events, key=lambda event: event["timestamp"])


def _split_session_events(
    events: List[Dict[str, object]],
) -> List[List[Dict[str, object]]]:
    """Break one session's events at idle gaps or once evidence would overflow.

    A single Claude/Codex session can run continuously for many hours with no
    idle gap at all, so gap detection alone doesn't bound unit size: split on
    accumulated evidence length too, so no chunk's evidence exceeds what
    WorkUnit.prompt() can actually pass to the synthesizer before truncating.
    """
    chunks: List[List[Dict[str, object]]] = []
    current: List[Dict[str, object]] = []
    current_length = 0
    previous_timestamp = None
    for event in events:
        line_length = len(
            f"[{event['timestamp'].isoformat()}] {event['source']} "
            f"{event['role']}: {event['content']}"
        )
        idle = (
            previous_timestamp is not None
            and event["timestamp"] - previous_timestamp > SESSION_GAP_THRESHOLD
        )
        oversized = bool(current) and current_length + line_length > MAX_UNIT_EVIDENCE
        if current and (idle or oversized):
            chunks.append(current)
            current = []
            current_length = 0
        current.append(event)
        current_length += line_length
        previous_timestamp = event["timestamp"]
    if current:
        chunks.append(current)
    return chunks


def _cap_units_per_day(units: List[WorkUnit]) -> List[WorkUnit]:
    """Cap chunks per session first so one long session can't crowd out a day.

    Splitting sessions into evidence-sized chunks can turn one long session
    into far more than MAX_DAILY_WORK_UNITS candidates on its own. Keep each
    session's own highest-scoring chunks before ranking across the whole day,
    so other sessions that day still get a fair shot at the remaining slots.

    A desktop app session is short next to a day of CLI work and would never
    make the ranking, so its best chunk gets a slot first.
    """
    by_session: Dict[Tuple[str, str, str], List[WorkUnit]] = {}
    for unit in units:
        by_session.setdefault((unit.project, unit.source, unit.session_id), []).append(
            unit
        )
    survivors = [
        unit
        for group in by_session.values()
        for unit in sorted(group, key=lambda unit: unit.score, reverse=True)[
            :MAX_SESSION_WORK_UNITS
        ]
    ]
    ranked = sorted(survivors, key=lambda unit: unit.score, reverse=True)
    reserved: Dict[Tuple[str, str, str], WorkUnit] = {}
    for unit in ranked:
        if unit.source in DESKTOP_SOURCES:
            reserved.setdefault((unit.project, unit.source, unit.session_id), unit)
    first = list(reserved.values())
    rest = [unit for unit in ranked if not any(unit is kept for kept in first)]
    return sorted(
        (first + rest)[:MAX_DAILY_WORK_UNITS], key=lambda unit: unit.score, reverse=True
    )


def build_work_units(
    events: Iterable[Dict[str, object]], commits: Iterable[Commit]
) -> Dict[str, List[WorkUnit]]:
    """Group normalized events and associate each unit with its nearest commit."""
    groups: Dict[Tuple[str, str, str, str], List[Dict[str, object]]] = {}
    for event in events:
        key = (
            event["date"],
            event["project"],
            event["source"],
            event["session_id"],
        )
        groups.setdefault(key, []).append(event)

    commits_by_date: Dict[str, List[Commit]] = {}
    for commit in commits:
        commits_by_date.setdefault(commit.timestamp.date().isoformat(), []).append(commit)

    units_by_date: Dict[str, List[WorkUnit]] = {}
    for (date, project, source, session_id), unit_events in groups.items():
        for chunk_events in _split_session_events(unit_events):
            unit = WorkUnit(
                date=date,
                project=project,
                source=source,
                session_id=session_id,
                start=chunk_events[0]["timestamp"],
                end=chunk_events[-1]["timestamp"],
                events=[
                    {
                        "timestamp": event["timestamp"].isoformat(),
                        "source": str(event["source"]),
                        "role": str(event["role"]),
                        "content": str(event["content"]),
                    }
                    for event in chunk_events
                ],
            )
            candidates = [
                commit
                for commit in commits_by_date.get(date, [])
                if commit.project == project and commit.timestamp >= unit.end
            ]
            if candidates:
                nearest = min(candidates, key=lambda commit: commit.timestamp)
                if nearest.timestamp - unit.end <= COMMIT_ASSOCIATION_WINDOW:
                    unit.commits = [nearest]
            units_by_date.setdefault(date, []).append(unit)

    for date, date_commits in commits_by_date.items():
        if date not in units_by_date:
            units_by_date[date] = [
                WorkUnit(
                    date=date,
                    project=commit.project,
                    source="git",
                    session_id=commit.id,
                    start=commit.timestamp,
                    end=commit.timestamp,
                    events=[
                        {
                            "timestamp": commit.timestamp.isoformat(),
                            "source": "git",
                            "role": "commit",
                            "content": commit.title,
                        }
                    ],
                    commits=[commit],
                )
                for commit in date_commits
            ]

    return {date: _cap_units_per_day(units) for date, units in units_by_date.items()}


def fingerprint_work_day(units: Iterable[WorkUnit], commits: Iterable[Commit]) -> str:
    """Return a stable input fingerprint for an incremental daily note."""
    lines = [
        f"{unit.project}|{unit.source}|{unit.session_id}|{unit.start.isoformat()}|"
        f"{unit.end.isoformat()}|{'|'.join(event['content'] for event in unit.events)}"
        for unit in units
    ]
    lines.extend(
        f"{commit.id}|{commit.title}|{commit.project}|{commit.timestamp.isoformat()}"
        for commit in commits
    )
    return sha256("\n".join(sorted(lines)).encode("utf-8")).hexdigest()


@dataclass
class SessionDay:
    """One session's activity on one date: time spent and API usage."""

    minutes: int = 0
    usage: Usage = field(default_factory=Usage)


def session_day_totals(
    events: Iterable[Dict[str, object]], usage: Iterable[Dict[str, object]]
) -> Dict[Tuple[str, str, str], SessionDay]:
    """Totals per (date, source, session id) over every event and API response.

    Covers whole sessions, including the parts the daily cap leaves out of a note.
    Time is the sum of the pauses between consecutive activity that are at most
    ACTIVE_GAP_THRESHOLD; API responses count as activity, since tool calls carry
    no text events.
    """
    moments: Dict[Tuple[str, str, str], List[datetime]] = {}
    totals: Dict[Tuple[str, str, str], SessionDay] = {}
    for event in events:
        key = (str(event["date"]), str(event["source"]), str(event["session_id"]))
        moments.setdefault(key, []).append(event["timestamp"])
    for record in usage:
        timestamp = record["timestamp"]
        key = (timestamp.date().isoformat(), str(record["source"]), str(record["session_id"]))
        moments.setdefault(key, []).append(timestamp)
        totals.setdefault(key, SessionDay()).usage.add(record["usage"])
    for key, timestamps in moments.items():
        timestamps.sort()
        active = sum(
            (
                later - earlier
                for earlier, later in zip(timestamps, timestamps[1:])
                if later - earlier <= ACTIVE_GAP_THRESHOLD
            ),
            timedelta(),
        )
        totals.setdefault(key, SessionDay()).minutes = round(active.total_seconds() / 60)
    return totals
