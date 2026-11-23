"""Launcher regression: local standby must be independent of pilot secrets."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import httpx
from scripts import run_api_co_id as launcher

SCRIPT = Path(launcher.__file__)


class StandbyLauncherTests(unittest.TestCase):
    def environment(self):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith('BICONNECT_')}
        env.update(BICONNECT_API_CO_ID_MODE='MOCK', BICONNECT_API_CO_ID_API_KEY='',
                   BICONNECT_API_CO_ID_WEBHOOK_SECRET='', BICONNECT_API_CO_ID_QUEUE_KEY='',
                   BICONNECT_API_CO_ID_APPROVAL_REFERENCE='', BICONNECT_API_CO_ID_EXPIRES_AT='')
        backend_dir = str(SCRIPT.parents[1])
        venv_site = str(SCRIPT.parents[1] / '.venv' / 'Lib' / 'site-packages')
        current_pp = env.get('PYTHONPATH', '')
        parts = [p for p in current_pp.split(os.pathsep) if p]
        if backend_dir not in parts:
            parts.insert(0, backend_dir)
        if os.path.isdir(venv_site) and venv_site not in parts:
            parts.insert(0, venv_site)
        env['PYTHONPATH'] = os.pathsep.join(parts)
        return env

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], env=self.environment(),
                              capture_output=True, encoding='utf-8', errors='replace', timeout=20)

    def test_standby_bypasses_config_and_pilot_imports(self):
        import builtins
        original = builtins.__import__
        def guarded(name, *args, **kwargs):
            if name.startswith(('app.core.config', 'app.integrations', 'app.services', 'sqlalchemy')):
                raise AssertionError('standby imported an operational dependency')
            return original(name, *args, **kwargs)
        with patch.object(sys, 'argv', [str(SCRIPT), '--standby']), patch.object(launcher, 'serve') as serve:
            with patch('builtins.__import__', side_effect=guarded):
                self.assertEqual(launcher.main(), 0)
        serve.assert_called_once()

    def test_actual_http_without_key_secret_or_approval_and_timeout(self):
        probe = socket.socket(); probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]; probe.close()
        # Invalid global settings and nonexistent env-file must not affect standby.
        env = self.environment(); env['BICONNECT_ENVIRONMENT'] = 'unread-invalid-fixture'
        child = subprocess.Popen([sys.executable, str(SCRIPT), '--standby', '--env-file',
            'nonexistent-standby-fixture.env', '--port', str(port), '--run-seconds', '5'],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            with httpx.Client(base_url=f'http://127.0.0.1:{port}', trust_env=False, timeout=.5) as client:
                response = None
                for _ in range(80):
                    try:
                        response = client.post('/webhooks/api-co-id', json={}); break
                    except httpx.TransportError:
                        if child.poll() is not None: break
                        time.sleep(.05)
                self.assertIsNotNone(response)
                self.assertEqual(response.status_code, 503)
                for path in ('/docs', '/admin', '/orders', '/health', '/openapi.json'):
                    self.assertEqual(client.get(path).status_code, 404)
            stdout, stderr = child.communicate(timeout=12)
            self.assertEqual(child.returncode, 0)
            self.assertNotIn(b'unread-invalid-fixture', stdout+stderr)
            with socket.socket() as connection:
                self.assertNotEqual(connection.connect_ex(('127.0.0.1', port)), 0)
        finally:
            if child.poll() is None: child.terminate(); child.wait(5)

    def test_occupied_port_structured_error(self):
        with socket.socket() as owner:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                owner.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            owner.bind(('127.0.0.1', 0)); owner.listen()
            result = self.run_cli('--standby', '--port', str(owner.getsockname()[1]), '--run-seconds', '1')
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stderr)['code'], 'PORT_UNAVAILABLE')

    def test_invalid_limits_structured_error(self):
        result = self.run_cli('--standby', '--run-seconds', '0')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stderr)['code'], 'INVALID_LISTENER_LIMITS')

    def test_ingress_worker_still_require_env_and_approval(self):
        for mode in ('--ingress', '--worker'):
            result = self.run_cli(mode)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stderr)['code'], 'PRIVATE_ENV_FILE_REQUIRED')
        with tempfile.TemporaryDirectory() as directory:
            private = Path(directory)/'fixture.env'
            private.write_text('BICONNECT_API_CO_ID_MODE=MOCK\n', encoding='utf-8')
            for mode in ('--ingress', '--worker'):
                result = self.run_cli(mode, '--env-file', str(private))
                self.assertEqual(result.returncode, 1)
                self.assertEqual(json.loads(result.stderr)['code'], 'PILOT_AUTHORIZATION_OR_CONFIGURATION_DENIED')
                result = self.run_cli(mode, '--env-file', str(private), '--approve-ingress', '--approve-send')
                self.assertEqual(result.returncode, 1)
                self.assertEqual(json.loads(result.stderr)['code'], 'PILOT_AUTHORIZATION_OR_CONFIGURATION_DENIED')

    def test_config_error_variable_name_only(self):
        with tempfile.TemporaryDirectory() as directory:
            private = Path(directory)/'fixture.env'
            private.write_text('BICONNECT_API_CO_ID_MODE=PRIVATE_CANARY_INVALID\n', encoding='utf-8')
            # environment() sets MODE=MOCK, so remove it for this file-validation case.
            env = self.environment(); env.pop('BICONNECT_API_CO_ID_MODE')
            result = subprocess.run([sys.executable, str(SCRIPT), '--check', '--env-file', str(private)],
                env=env, capture_output=True, encoding='utf-8', timeout=20)
            self.assertEqual(result.returncode, 1)
            error = json.loads(result.stderr)
            self.assertEqual(error['code'], 'CONFIG_INVALID')
            self.assertIn('BICONNECT_API_CO_ID_MODE', error['variables'])
            self.assertNotIn('PRIVATE_CANARY_INVALID', result.stdout+result.stderr)

    def test_unexpected_error_is_redacted(self):
        self.assertEqual(json.loads(launcher.safe_failure(RuntimeError('private-canary'), True)),
                         {'code': 'STANDBY_STARTUP_FAILED'})
