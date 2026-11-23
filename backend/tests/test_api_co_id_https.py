import json
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from scripts import run_api_co_id_https as workflow
from scripts.run_api_co_id import create_standby, serve


class HttpsWorkflowTests(unittest.TestCase):
    def test_url_only_matches_actual_quick_tunnel_host(self):
        self.assertEqual(workflow.URL_RE.search('url https://one-two.trycloudflare.com active').group(0),
                         'https://one-two.trycloudflare.com')
        for text in ('https://example.com', 'http://one.trycloudflare.com', 'https://one.trycloudflare.com.evil.test'):
            self.assertIsNone(workflow.URL_RE.search(text))

    def test_public_requires_explicit_approval_before_listener(self):
        with patch.object(sys, 'argv', ['workflow']), patch.object(workflow, 'serve') as server, patch.object(workflow.subprocess, 'Popen') as child:
            with self.assertRaises(workflow.WorkflowProblem): workflow.main()
            server.assert_not_called(); child.assert_not_called()

    def test_probe_requires_exact_standby_not_cloudflare_503(self):
        def error(request):
            return httpx.Response(503, text='cloudflare error')
        original = httpx.Client
        with patch('httpx.Client', side_effect=lambda **kwargs: original(transport=httpx.MockTransport(error), **kwargs)):
            with self.assertRaises(Exception): workflow.probe('https://fixture.invalid')

    def test_probe_checks_all_sensitive_routes(self):
        seen = []
        def handler(request):
            seen.append(request.url.path)
            return httpx.Response(503 if request.method == 'POST' else 404,
                json={'detail': workflow.DETAIL if request.method == 'POST' else 'Not Found'})
        original = httpx.Client
        with patch('httpx.Client', side_effect=lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs)):
            result = workflow.probe('https://fixture.invalid')
        self.assertEqual(len(result), 8)
        self.assertIn('/admin', seen); self.assertIn('/payments', seen)

    def test_occupied_port_never_attaches_without_identity_check(self):
        args = ['workflow', '--approve-public-standby', '--cloudflared', sys.executable]
        with patch.object(sys, 'argv', args), patch('socket.socket') as socket_factory, patch.object(workflow.subprocess, 'Popen') as child:
            socket_factory.return_value.__enter__.return_value.bind.side_effect = OSError()
            with self.assertRaisesRegex(workflow.WorkflowProblem, 'PORT_UNAVAILABLE'):
                workflow.main()
            child.assert_not_called()
        with patch.object(sys, 'argv', args+['--reuse-verified-standby']), patch('socket.socket') as socket_factory, patch.object(workflow, 'probe', side_effect=workflow.WorkflowProblem('STANDBY_IDENTITY_CHECK_FAILED')), patch.object(workflow.subprocess, 'Popen') as child:
            socket_factory.return_value.__enter__.return_value.bind.side_effect = OSError()
            with self.assertRaisesRegex(workflow.WorkflowProblem, 'STANDBY_IDENTITY_CHECK_FAILED'):
                workflow.main()
            child.assert_not_called()

    def test_managed_listener_external_stop_and_restart(self):
        with socket.socket() as candidate:
            candidate.bind(('127.0.0.1', 0)); port = candidate.getsockname()[1]
        for _ in range(2):
            stop = threading.Event()
            errors = []
            def run():
                try: serve(create_standby(), port, 20, stop)
                except Exception as error: errors.append(type(error).__name__)
            thread = threading.Thread(target=run, daemon=True); thread.start()
            try:
                for _ in range(100):
                    try:
                        workflow.probe(f'http://127.0.0.1:{port}'); break
                    except Exception: time.sleep(.02)
                else: self.fail('standby did not start')
            finally:
                stop.set(); thread.join(5)
            self.assertFalse(thread.is_alive()); self.assertEqual(errors, [])

    @unittest.skipUnless(sys.platform == 'win32', 'Windows owned-child lifetime guard')
    def test_owned_cloudflared_job_cleanup_without_network(self):
        # Child is a sleeping Python fixture, not cloudflared; no public tunnel.
        py_exe = sys.executable if os.path.exists(sys.executable) else getattr(sys, '_base_executable', sys.executable)
        child = subprocess.Popen([py_exe, '-c', 'import time;time.sleep(60)'],
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            job = workflow.ChildJob(child)
            job.close()
            child.wait(5)
            self.assertIsNotNone(child.poll())
        finally:
            if child.poll() is None: child.terminate(); child.wait(5)
