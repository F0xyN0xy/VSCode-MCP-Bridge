"""Regression tests for tunnel-client readiness diagnostics."""

import unittest
from types import SimpleNamespace

from bridge_manager.wizard import SetupWizard


class FakeVariable:
    def __init__(self, value=""):
        self.value = value

    def set(self, value):
        self.value = value

    def get(self):
        return self.value


class FakeWidget:
    def __init__(self):
        self.options = {}

    def configure(self, **kwargs):
        self.options.update(kwargs)


class SetupWizardDiagnosticsTests(unittest.TestCase):
    def make_wizard(self):
        wizard = SetupWizard.__new__(SetupWizard)
        wizard.runtime = SimpleNamespace(is_running=True)
        wizard.server_path = FakeVariable("server.py")
        wizard.diag_vars = {
            "process": FakeVariable(),
            "control": FakeVariable(),
            "mcp": FakeVariable(),
            "workspace": FakeVariable(),
        }
        wizard.header_status = FakeWidget()
        wizard._control_plane_state = "Starting…"
        return wizard

    def test_dispatcher_activity_marks_control_plane_connected(self):
        wizard = self.make_wizard()

        wizard._refresh_diagnostics([
            "INFO dispatcher forwarded command to MCP server client_instance_id=abc\n"
        ])

        self.assertEqual(wizard.diag_vars["control"].get(), "Connected")
        self.assertEqual(wizard.header_status.options["text"], "● CONNECTED")

    def test_connected_state_survives_when_activity_moves_out_of_log_tail(self):
        wizard = self.make_wizard()
        wizard._refresh_diagnostics([
            "INFO dispatcher forwarded command to MCP server\n"
        ])

        wizard._refresh_diagnostics([
            "INFO dispatcher waiting for next command\n"
        ])

        self.assertEqual(wizard.diag_vars["control"].get(), "Connected")

    def test_metadata_fetch_is_reported_as_authenticated(self):
        wizard = self.make_wizard()

        wizard._refresh_diagnostics(["INFO tunnel metadata fetched\n"])

        self.assertEqual(wizard.diag_vars["control"].get(), "Authenticated")
        self.assertEqual(wizard.header_status.options["text"], "● AUTHENTICATED")

    def test_auth_failure_overrides_previous_connected_state(self):
        wizard = self.make_wizard()
        wizard._refresh_diagnostics(["INFO dispatcher forwarded command to MCP server\n"])

        wizard._refresh_diagnostics(["ERROR 401 Unauthorized\n"])

        self.assertEqual(wizard.diag_vars["control"].get(), "Auth error")
        self.assertEqual(wizard.header_status.options["text"], "● NEEDS ATTENTION")

    def test_stopped_runtime_resets_control_plane_state(self):
        wizard = self.make_wizard()
        wizard._control_plane_state = "Connected"
        wizard.runtime.is_running = False

        wizard._refresh_diagnostics([])

        self.assertEqual(wizard.diag_vars["control"].get(), "Offline")
        self.assertEqual(wizard._control_plane_state, "Offline")


if __name__ == "__main__":
    unittest.main()
