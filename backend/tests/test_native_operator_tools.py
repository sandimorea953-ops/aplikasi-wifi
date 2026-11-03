import hashlib,hmac,json,tempfile,unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import httpx
from pydantic import SecretStr
from scripts.native_webhook_ops import safe_probe,private_path
from scripts.run_native_webhook_https import read_public_approval
from scripts import m10_capture_session

class OperatorToolsTests(unittest.TestCase):
    def test_public_start_without_approval_constructs_no_process(self):
        from scripts.run_native_webhook_https import main
        with patch('sys.argv',['tool','--approval','unused','--session-dir','unused']),patch('scripts.run_native_webhook_https.subprocess.Popen') as process:
            with self.assertRaises(ValueError):main()
            process.assert_not_called()
    def test_route_isolation_probe_with_fake_http_only(self):
        calls=[]
        def respond(request):
            calls.append(request)
            if request.method=='POST':return httpx.Response(503,json={'detail':'Native webhook processing disabled'})
            return httpx.Response(404,json={'detail':'Not Found'})
        self.assertEqual(safe_probe('http://127.0.0.1:8792',transport=httpx.MockTransport(respond))['GET /admin'],404)
        self.assertEqual(len(calls),9)
    def test_probe_rejects_wrong_hosts_before_http(self):
        for url in ('https://example.com','http://127.0.0.1:8012','https://x.trycloudflare.com.evil.test','https://x.trycloudflare.com/a'):
            with self.subTest(url=url),self.assertRaises(ValueError):safe_probe(url)
    def test_private_path_rejects_workspace_source(self):
        with self.assertRaises(ValueError):private_path(Path(__file__))
    def test_signed_approval_expiry_scope_and_forgery(self):
        config=SimpleNamespace(api_co_id_queue_key=SecretStr('test-only-key'),api_co_id_approval_reference='test-approval')
        now=datetime.now(timezone.utc)
        item={'id':'offline-test','starts_at':(now-timedelta(seconds=2)).isoformat(),'expires_at':(now+timedelta(minutes=10)).isoformat(),
            'approval_reference':'test-approval','origin':'http://127.0.0.1:8792','purpose':'NATIVE_WEBHOOK_CAPTURE_ONLY'}
        with tempfile.TemporaryDirectory() as directory,patch('scripts.run_native_webhook_https.private_path',side_effect=lambda p:Path(p)):
            path=Path(directory)/'approval.json'
            def write(value,forged=False):
                canonical=json.dumps(value,sort_keys=True,separators=(',',':')).encode()
                signature=hmac.new(b'test-only-key',b'native-public-v1:'+canonical,hashlib.sha256).hexdigest()
                path.write_text(json.dumps({'approval':value,'signature':'bad' if forged else signature}),encoding='utf-8')
            write(item);self.assertEqual(read_public_approval(path,config)['id'],'offline-test')
            write(item,True)
            with self.assertRaises(ValueError):read_public_approval(path,config)
            for change in ({'origin':'http://127.0.0.1:8012'},{'approval_reference':'forged'},{'expires_at':(now-timedelta(seconds=1)).isoformat()}):
                write({**item,**change})
                with self.assertRaises(ValueError):read_public_approval(path,config)

    def test_capture_session_stale_artifact_archiving(self):
        with tempfile.TemporaryDirectory() as td:
            private = Path(td) / '.private'
            private.mkdir(parents=True)
            stop_file = private / 'api-co-id-native-webhook.stop'
            stop_file.write_text('OLD_STOP', encoding='utf-8')
            permit_file = private / 'm10-capture-current-permit.json'
            permit_file.write_text(json.dumps({'permit': {'expires_at': '2020-01-01T00:00:00Z'}}), encoding='utf-8')
            
            with patch.object(m10_capture_session, 'PRIVATE', private), \
                 patch.object(m10_capture_session, 'STOP_FILE', stop_file), \
                 patch.object(m10_capture_session, 'PERMIT', permit_file), \
                 patch.object(m10_capture_session, 'OLD_OPERATOR_STOP', private / 'old.stop'):
                archived = m10_capture_session.archive_stale_session_artifacts()
                self.assertIsNotNone(archived)
                self.assertFalse(stop_file.exists())
                self.assertFalse(permit_file.exists())
                self.assertTrue((private / 'capture_session_audit.jsonl').exists())

    def test_capture_session_readiness_probe_handles_timeout(self):
        # Probing a port where nothing is listening returns False within short timeout
        self.assertFalse(m10_capture_session.probe_readiness(port=59999, timeout=0.3))
