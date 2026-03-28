"""Tests for machine ID generation."""

from azure_ops_mcp.machine_id import get_machine_id


class TestMachineId:
    def test_deterministic(self):
        id1 = get_machine_id()
        id2 = get_machine_id()
        assert id1 == id2

    def test_is_sha256(self):
        mid = get_machine_id()
        assert len(mid) == 64
        assert all(c in "0123456789abcdef" for c in mid)

    def test_not_empty(self):
        assert len(get_machine_id()) > 0
