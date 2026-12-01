"""Service lifecycle checks with fake endpoints/processes; no benchmark claims."""
import errno
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import urllib.error

import run_with_local_services as local


class LocalServiceTests(unittest.TestCase):
    def test_permission_denial_never_launches_an_alternate_process(self):
        opener = Mock()
        opener.open.side_effect = urllib.error.URLError(PermissionError(errno.EPERM, "denied"))
        with patch.object(local.urllib.request, "build_opener", return_value=opener), \
             patch.object(local.subprocess, "Popen") as spawn:
            with self.assertRaisesRegex(RuntimeError, "access failed"):
                with local.service(local.OLLAMA, 200, ["ollama", "serve"], {}, Path("unused")):
                    self.fail("Denied access cannot be ready")
            spawn.assert_not_called()

    def test_existing_service_is_reused_without_start_or_stop(self):
        with patch.object(local, "probe", return_value=(200, {})), \
             patch.object(local.subprocess, "Popen") as spawn:
            with local.service(local.OLLAMA, 200, ["ollama", "serve"], {}, Path("unused")):
                pass
            spawn.assert_not_called()

    def test_new_service_is_stopped_when_pilot_fails(self):
        process = Mock()
        process.poll.return_value = None
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(local, "probe", side_effect=[(None, {}), (200, {})]), \
             patch.object(local.subprocess, "Popen", return_value=process):
            with self.assertRaisesRegex(RuntimeError, "pilot failed"):
                with local.service(local.OLLAMA, 200, ["ollama", "serve"], {}, Path(folder) / "service.log"):
                    raise RuntimeError("pilot failed")
            process.terminate.assert_called_once()
            process.wait.assert_called_once_with(timeout=10)

    def test_unexpected_listener_is_left_unchanged(self):
        with patch.object(local, "probe", return_value=(403, {})), \
             patch.object(local.subprocess, "Popen") as spawn:
            with self.assertRaisesRegex(RuntimeError, "left unchanged"):
                with local.service(local.GATE, 401, ["caddy", "run"], {}, Path("unused")):
                    self.fail("Wrong listener cannot be ready")
            spawn.assert_not_called()

    def test_http_auth_rejection_is_reported_as_a_status(self):
        opener = Mock()
        opener.open.side_effect = urllib.error.HTTPError(local.GATE, 401, "unauthorized", {}, None)
        with patch.object(local.urllib.request, "build_opener", return_value=opener):
            self.assertEqual(local.probe(local.GATE), (401, {}))

    def test_gate_without_authentication_is_rejected(self):
        with patch.object(local, "probe", return_value=(200, {})):
            with self.assertRaisesRegex(RuntimeError, "reject missing"):
                local.verify_gate("never-printed")

    def test_gate_requires_both_study_models(self):
        for models, accepted in [(local.MODELS, True), (local.MODELS[:1], False)]:
            responses = [(401, {}), (401, {}), (200, {"data": [{"id": m} for m in models]})]
            with self.subTest(models=models), patch.object(local, "probe", side_effect=responses):
                if accepted:
                    local.verify_gate("never-printed")
                else:
                    with self.assertRaisesRegex(RuntimeError, "both cached study models"):
                        local.verify_gate("never-printed")

    def test_existing_key_requires_private_permissions_and_valid_format(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "local.env"
            key = "a" * 48
            path.write_text("MODEL_API_KEY=" + key + "\n")
            path.chmod(0o600)
            self.assertEqual(local.read_key(path), key)
            path.chmod(0o644)
            with self.assertRaisesRegex(RuntimeError, "mode 600"):
                local.read_key(path)
            path.chmod(0o600)
            path.write_text("MODEL_API_KEY=invalid\n")
            with self.assertRaisesRegex(RuntimeError, "hexadecimal"):
                local.read_key(path)
