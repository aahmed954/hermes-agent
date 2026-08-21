"""Contracts for parsing/classifying ``npm audit --json`` output.

These are invariants about how the audit graph relates to doctor's decisions,
not snapshots of the current advisory set — the real report changes every time
an upstream package publishes, so asserting "there are 8 highs" would be a
change-detector (see AGENTS.md, "Don't write change-detector tests").
"""

import pytest

from hermes_cli.npm_audit import (
    classify_runtime_exposure,
    is_ghsa_id,
    parse_audit_report,
    partition_acked,
    remediation_hint,
)

BRACE = "GHSA-mh99-v99m-4gvg"
ROUTER = "GHSA-qwww-vcr4-c8h2"


def _advisory(ghsa, name, severity="high"):
    return {
        "source": 1124334,
        "name": name,
        "title": f"{name} is vulnerable",
        "url": f"https://github.com/advisories/{ghsa}",
        "severity": severity,
    }


@pytest.fixture
def report():
    """Shaped like a real `npm audit --json --workspace web` report.

    The load-bearing detail: ``react-router-dom`` and ``eslint`` carry no
    advisory object of their own — only a **string** naming the package they
    inherit from. That is how npm actually reports propagation.
    """
    return {
        "vulnerabilities": {
            "brace-expansion": {
                "severity": "high",
                "isDirect": False,
                "via": [_advisory(BRACE, "brace-expansion")],
                "effects": ["minimatch"],
            },
            "minimatch": {
                "severity": "high",
                "isDirect": False,
                "via": ["brace-expansion"],
                "effects": ["eslint"],
            },
            "eslint": {
                "severity": "high",
                "isDirect": True,
                "via": ["minimatch"],
                "effects": [],
            },
            "react-router": {
                "severity": "high",
                "isDirect": False,
                "via": [_advisory(ROUTER, "react-router")],
                "effects": ["react-router-dom"],
            },
            "react-router-dom": {
                "severity": "high",
                "isDirect": True,
                "via": ["react-router"],
                "effects": [],
            },
        },
        "metadata": {"vulnerabilities": {"critical": 0, "high": 5, "moderate": 0, "total": 5}},
    }


WEB_PKG = {
    "dependencies": {"react-router-dom": "^7.17.0"},
    "devDependencies": {"eslint": "^9.39.4"},
}


class TestViaAttribution:
    def test_string_via_resolves_to_the_originating_advisory(self, report):
        """A package whose only `via` is a parent's NAME still attributes to that GHSA.

        This is the whole reason the module walks the graph: npm gives
        `react-router-dom` no advisory object at all.
        """
        summary = parse_audit_report(report)
        assert summary.entries["react-router-dom"].advisory_ids == frozenset({ROUTER})
        assert summary.entries["eslint"].advisory_ids == frozenset({BRACE})

    def test_entries_collapse_to_fewer_distinct_advisories(self, report):
        summary = parse_audit_report(report)
        assert summary.total == len(report["vulnerabilities"])
        assert len(summary.advisory_ids) < summary.total

    def test_cycles_do_not_hang(self):
        cyclic = {
            "vulnerabilities": {
                "a": {"severity": "high", "isDirect": False, "via": [_advisory(BRACE, "a"), "b"]},
                "b": {"severity": "high", "isDirect": False, "via": ["a"]},
            }
        }
        summary = parse_audit_report(cyclic)
        assert summary.entries["b"].advisory_ids == frozenset({BRACE})


class TestPartitionAcked:
    def test_acking_a_parent_clears_the_entries_it_propagated_into(self, report):
        """Acking one GHSA must move every entry deriving from it, not just its source."""
        summary = parse_audit_report(report)
        blocking, acknowledged = partition_acked(summary, [ROUTER])
        assert set(acknowledged.entries) == {"react-router", "react-router-dom"}
        assert set(blocking.entries) == {"brace-expansion", "minimatch", "eslint"}

    def test_counts_come_from_the_partition_not_the_metadata_block(self, report):
        """npm's metadata counts entries and cannot express an ack."""
        summary = parse_audit_report(report)
        blocking, acknowledged = partition_acked(summary, [ROUTER])
        assert blocking.total + acknowledged.total == report["metadata"]["vulnerabilities"]["total"]
        assert blocking.total < report["metadata"]["vulnerabilities"]["total"]

    def test_acking_everything_leaves_nothing_blocking(self, report):
        summary = parse_audit_report(report)
        blocking, acknowledged = partition_acked(summary, [BRACE, ROUTER])
        assert blocking.total == 0
        assert acknowledged.advisory_ids == {BRACE, ROUTER}

    def test_unacked_advisory_keeps_a_shared_entry_blocking(self):
        """An entry hit by two advisories stays blocking until BOTH are acked."""
        both = {
            "vulnerabilities": {
                "shared": {
                    "severity": "high",
                    "isDirect": True,
                    "via": [_advisory(BRACE, "shared"), _advisory(ROUTER, "shared")],
                }
            }
        }
        summary = parse_audit_report(both)
        blocking, _ = partition_acked(summary, [BRACE])
        assert "shared" in blocking.entries

    def test_entry_with_no_attributable_advisory_stays_blocking(self):
        """An unrecognized shape must fail loud, never vanish from the count."""
        odd = {"vulnerabilities": {"mystery": {"severity": "high", "isDirect": True, "via": []}}}
        blocking, acknowledged = partition_acked(parse_audit_report(odd), [BRACE, ROUTER])
        assert "mystery" in blocking.entries
        assert not acknowledged.entries


class TestRuntimeExposure:
    def test_devdependency_only_advisories_are_build_only(self, report):
        summary = parse_audit_report(report)
        blocking, _ = partition_acked(summary, [ROUTER])  # leaves the eslint chain
        build_only, runtime = classify_runtime_exposure(blocking, WEB_PKG)
        assert build_only is True
        assert runtime == []

    def test_a_runtime_dependency_is_reported_by_name(self, report):
        """The case doctor previously mislabeled as 'build-time tooling'."""
        summary = parse_audit_report(report)
        blocking, _ = partition_acked(summary, [BRACE])  # leaves the react-router chain
        build_only, runtime = classify_runtime_exposure(blocking, WEB_PKG)
        assert build_only is False
        assert runtime == ["react-router-dom"]

    def test_undeclared_package_errs_toward_runtime(self):
        """Unknown provenance must warn, not reassure."""
        report = {
            "vulnerabilities": {
                "mystery": {"severity": "high", "isDirect": True, "via": [_advisory(BRACE, "mystery")]}
            }
        }
        build_only, runtime = classify_runtime_exposure(parse_audit_report(report), WEB_PKG)
        assert build_only is False
        assert runtime == ["mystery"]


class TestGhsaValidation:
    @pytest.mark.parametrize("good", [BRACE, ROUTER, "ghsa-mh99-v99m-4gvg"])
    def test_accepts_real_ids(self, good):
        assert is_ghsa_id(good)

    @pytest.mark.parametrize(
        "bad",
        ["", "   ", "GHSA", "GHSA-short", "CVE-2024-1234", "GHSA-mh99-v99m", "not-an-id", None],
    )
    def test_rejects_everything_else(self, bad):
        assert not is_ghsa_id(bad)


class TestRemediationHint:
    def test_workspace_targets_get_no_command(self):
        """`npm audit fix --workspace` crashes arborist — never suggest it."""
        assert remediation_hint("/repo", ["--workspace", "web"]) is None

    def test_non_workspace_targets_get_a_command(self):
        assert "npm audit fix" in remediation_hint("/repo", ["--workspaces=false"])
        assert "npm audit fix" in remediation_hint("/repo", [])


def test_empty_report_is_clean():
    summary = parse_audit_report({})
    assert summary.total == 0
    blocking, acknowledged = partition_acked(summary, [])
    assert not blocking.entries and not acknowledged.entries
