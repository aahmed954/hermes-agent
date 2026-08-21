"""Round-trip contracts for npm advisory acknowledgement.

Exercises the real config read/write path against a temp ``HERMES_HOME``
rather than mocking the persistence — an ack that doesn't survive a reload is
the failure mode that matters.
"""

import pytest

from hermes_cli.npm_audit import is_ghsa_id
from hermes_cli.security_advisories import (
    ack_npm_advisory,
    get_acked_npm_ids,
)

BRACE = "GHSA-mh99-v99m-4gvg"
ROUTER = "GHSA-qwww-vcr4-c8h2"


@pytest.fixture
def hermes_home(tmp_path, monkeypatch):
    """Isolated HERMES_HOME so acks never touch the developer's real config."""
    home = tmp_path / ".hermes"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    return home


class TestAckRoundTrip:
    def test_ack_persists_and_reloads(self, hermes_home):
        assert get_acked_npm_ids() == set()
        assert ack_npm_advisory(BRACE) is True
        assert BRACE in get_acked_npm_ids()

    def test_ack_is_idempotent(self, hermes_home):
        ack_npm_advisory(BRACE)
        ack_npm_advisory(BRACE)
        assert sorted(get_acked_npm_ids()) == [BRACE]

    def test_acks_accumulate_independently(self, hermes_home):
        ack_npm_advisory(BRACE)
        ack_npm_advisory(ROUTER)
        assert get_acked_npm_ids() == {BRACE, ROUTER}

    def test_empty_id_is_refused_and_writes_nothing(self, hermes_home):
        assert ack_npm_advisory("") is False
        assert ack_npm_advisory("   ") is False
        assert get_acked_npm_ids() == set()

    def test_npm_acks_do_not_leak_into_the_pypi_catalog_list(self, hermes_home):
        """The two ack namespaces are distinct and must not cross-contaminate."""
        from hermes_cli.security_advisories import get_acked_ids

        ack_npm_advisory(BRACE)
        assert BRACE not in get_acked_ids()
        assert BRACE in get_acked_npm_ids()


class TestConfigShape:
    def test_key_ships_in_default_config(self):
        from hermes_cli.config import DEFAULT_CONFIG

        assert isinstance(DEFAULT_CONFIG["security"]["acked_npm_advisories"], list)

    def test_malformed_config_value_degrades_to_empty(self, hermes_home):
        """A broken value must leave advisories firing, never silently mute them."""
        (hermes_home / "config.yaml").write_text(
            "security:\n  acked_npm_advisories: not-a-list\n", encoding="utf-8"
        )
        assert get_acked_npm_ids() == set()


class TestValidationGate:
    """The CLI validates by ID shape, since --ack exits before any audit runs."""

    def test_ghsa_shape_is_what_gates_the_npm_path(self):
        assert is_ghsa_id(BRACE)
        assert not is_ghsa_id("totally-made-up")

    def test_catalog_ids_are_not_mistaken_for_ghsa_ids(self):
        from hermes_cli.security_advisories import ADVISORIES

        for advisory in ADVISORIES:
            assert not is_ghsa_id(advisory.id), (
                f"catalog ID {advisory.id!r} would be routed to the npm ack path"
            )
