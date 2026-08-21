"""Pure parsing/classification helpers for ``npm audit --json`` output.

Extracted from the inline block in ``hermes_cli.doctor.run_doctor`` so the
decisions doctor makes about npm advisories are testable without reaching for
source-regex tests (see AGENTS.md, "Never read source code in tests").

Everything here is I/O-free: callers run the subprocess and render the result.

Two shape facts about ``npm audit --json`` drive this module, and both are easy
to get wrong:

1. ``metadata.vulnerabilities`` counts **package entries**, not advisories. A
   single GHSA that propagates through four packages is reported as four highs.
   Any count that has to reflect an acknowledgement must therefore be recomputed
   from the entry graph — the metadata block cannot express "minus one advisory".

2. Only the *originating* package carries the advisory object in its ``via``
   list. Downstream entries carry a bare **string** naming their parent, and no
   GHSA of their own. For example ``react-router-dom``'s ``via`` is
   ``["react-router"]``. Attribution has to resolve those strings back to a
   source advisory, or acknowledging a GHSA appears to do nothing to the
   packages it propagated into.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

# ``GHSA-`` followed by three or more 4-char base32-ish groups.
GHSA_ID_RE = re.compile(r"^GHSA-[23456789cfghjmpqrvwx]{4}(?:-[23456789cfghjmpqrvwx]{4}){2,}$", re.IGNORECASE)

_BLOCKING_SEVERITIES = ("critical", "high")


def is_ghsa_id(candidate: str) -> bool:
    """Return True when ``candidate`` looks like a GitHub advisory identifier.

    Used to validate ``hermes doctor --ack <id>`` without running an audit:
    the ack fast path deliberately exits before any npm subprocess runs, so
    validation cannot depend on live audit output (or on node_modules existing).
    """
    return bool(GHSA_ID_RE.match((candidate or "").strip()))


@dataclass(frozen=True)
class NpmAdvisory:
    """A single upstream advisory (one GHSA), regardless of how far it spread."""

    ghsa_id: str
    title: str
    severity: str
    source_package: str
    url: str = ""


@dataclass
class NpmAuditEntry:
    """One package entry in the audit report."""

    name: str
    severity: str
    is_direct: bool
    advisory_ids: frozenset[str] = field(default_factory=frozenset)
    effects: tuple[str, ...] = ()


@dataclass
class NpmAuditSummary:
    """Parsed audit report: distinct advisories plus the entries they reach."""

    entries: dict[str, NpmAuditEntry] = field(default_factory=dict)
    advisories: dict[str, NpmAdvisory] = field(default_factory=dict)

    @property
    def total(self) -> int:
        """Number of package entries at a blocking severity (matches npm's count)."""
        return sum(1 for e in self.entries.values() if e.severity in _BLOCKING_SEVERITIES)

    def count(self, severity: str) -> int:
        return sum(1 for e in self.entries.values() if e.severity == severity)

    @property
    def critical(self) -> int:
        return self.count("critical")

    @property
    def high(self) -> int:
        return self.count("high")

    @property
    def moderate(self) -> int:
        return self.count("moderate")

    @property
    def advisory_ids(self) -> set[str]:
        return set(self.advisories)


def parse_audit_report(audit_json: dict[str, Any]) -> NpmAuditSummary:
    """Parse ``npm audit --json`` output into advisories + the entries they reach.

    Resolves string ``via`` references (see module docstring) so that every
    entry knows which upstream GHSAs it derives from, not just the ones that
    happen to be described on the entry itself.
    """
    raw = (audit_json or {}).get("vulnerabilities") or {}
    summary = NpmAuditSummary()

    # Pass 1 — collect advisory objects and each entry's *direct* via links.
    direct_ids: dict[str, set[str]] = {}
    via_parents: dict[str, set[str]] = {}
    for name, node in raw.items():
        if not isinstance(node, dict):
            continue
        ids: set[str] = set()
        parents: set[str] = set()
        for via in node.get("via") or []:
            if isinstance(via, dict):
                ghsa = _ghsa_from_url(via.get("url", "")) or str(via.get("source", ""))
                if not ghsa:
                    continue
                ids.add(ghsa)
                summary.advisories.setdefault(
                    ghsa,
                    NpmAdvisory(
                        ghsa_id=ghsa,
                        title=str(via.get("title") or ""),
                        severity=str(via.get("severity") or node.get("severity") or ""),
                        source_package=str(via.get("name") or name),
                        url=str(via.get("url") or ""),
                    ),
                )
            elif isinstance(via, str) and via != name:
                parents.add(via)
        direct_ids[name] = ids
        via_parents[name] = parents

    # Pass 2 — propagate advisory ids down the via chain. Iterate to a fixed
    # point rather than recursing; npm's graph can contain cycles.
    resolved = {name: set(ids) for name, ids in direct_ids.items()}
    for _ in range(len(resolved) + 1):
        changed = False
        for name, parents in via_parents.items():
            for parent in parents:
                inherited = resolved.get(parent)
                if inherited and not inherited <= resolved[name]:
                    resolved[name] |= inherited
                    changed = True
        if not changed:
            break

    for name, node in raw.items():
        if not isinstance(node, dict):
            continue
        summary.entries[name] = NpmAuditEntry(
            name=name,
            severity=str(node.get("severity") or ""),
            is_direct=bool(node.get("isDirect")),
            advisory_ids=frozenset(resolved.get(name, set())),
            effects=tuple(node.get("effects") or ()),
        )
    return summary


def partition_acked(
    summary: NpmAuditSummary, acked_ids: Iterable[str]
) -> tuple[NpmAuditSummary, NpmAuditSummary]:
    """Split ``summary`` into (blocking, acknowledged).

    An entry moves to ``acknowledged`` only when **every** advisory it derives
    from has been acked — an entry that is also hit by an unacked advisory stays
    blocking. Counts are recomputed from the split graphs; ``metadata`` from the
    original report cannot represent a partition.

    Entries with no attributable advisory stay blocking: an unrecognized report
    shape must fail loud rather than silently vanish from the count.
    """
    acked = {str(a).strip() for a in (acked_ids or ()) if str(a).strip()}
    blocking = NpmAuditSummary()
    acknowledged = NpmAuditSummary()

    for name, entry in summary.entries.items():
        ids = set(entry.advisory_ids)
        is_acked = bool(ids) and ids <= acked
        target = acknowledged if is_acked else blocking
        target.entries[name] = entry
        for ghsa in ids:
            advisory = summary.advisories.get(ghsa)
            if advisory is None:
                continue
            # An acked entry contributes all of its (acked) advisories; a
            # blocking entry contributes only the ones still unacked, since
            # those are the actionable ones.
            if is_acked or ghsa not in acked:
                target.advisories.setdefault(ghsa, advisory)
    return blocking, acknowledged


def classify_runtime_exposure(
    summary: NpmAuditSummary, workspace_pkg_json: dict[str, Any]
) -> tuple[bool, list[str]]:
    """Return ``(build_only, runtime_packages)`` for the given entries.

    ``build_only`` is True when every advisory in ``summary`` reaches the
    workspace exclusively through ``devDependencies``. This replaces doctor's
    previous hardcoded "build-time tooling (not runtime)" note, which asserted
    the property per-workspace without ever checking it — and was wrong for
    ``web``, where ``react-router`` ships to the browser.
    """
    pkg = workspace_pkg_json or {}
    runtime_deps = set(pkg.get("dependencies") or {})
    dev_deps = set(pkg.get("devDependencies") or {})

    runtime_hits: set[str] = set()
    for name in _direct_dependents(summary):
        if name in runtime_deps:
            runtime_hits.add(name)
        elif name not in dev_deps:
            # Not declared by this workspace at all — could be hoisted from a
            # transitive runtime path. Treat as runtime: err toward warning.
            runtime_hits.add(name)
    return (not runtime_hits), sorted(runtime_hits)


def _direct_dependents(summary: NpmAuditSummary) -> set[str]:
    """Names of the workspace's own dependencies that the advisories reach."""
    direct = {e.name for e in summary.entries.values() if e.is_direct}
    if direct:
        return direct
    # No entry flagged isDirect (possible for a standalone package dir) — fall
    # back to entries nothing else depends on.
    return {e.name for e in summary.entries.values() if not e.effects}


def remediation_hint(npm_dir: Any, audit_extra: list[str]) -> str | None:
    """Return a manual fix command for an audit target, or None when unsafe.

    Detection (``npm audit --workspace <name>``) is read-only and safe, but
    ``npm audit fix --workspace <name>`` crashes on current npm with "Cannot
    read properties of null (reading 'edgesOut')" — an arborist bug with
    workspace-filtered audit fix. The root-level ``npm audit fix`` can crash on
    the same tree with "isDescendantOf", so do not hand the user a manual fix
    command for these build-tool advisories.
    """
    if audit_extra and audit_extra[0] == "--workspace":
        return None
    if audit_extra == ["--workspaces=false"]:
        return f"cd {npm_dir} && npm audit fix --workspaces=false"
    return f"cd {npm_dir} && npm audit fix"


def _ghsa_from_url(url: str) -> str:
    """Extract the GHSA id from an advisory URL, if it has one."""
    tail = str(url or "").rstrip("/").rsplit("/", 1)[-1]
    return tail if is_ghsa_id(tail) else ""
