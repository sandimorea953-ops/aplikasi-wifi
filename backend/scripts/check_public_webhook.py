"""Check the live tunnel without printing verify tokens or request URLs."""
import json
import re
import sys
from pathlib import Path
import httpx
from dotenv import dotenv_values

root = Path(__file__).resolve().parents[2]
text = (root / '.private/tunnel.stderr.log').read_text(errors='replace')
urls = re.findall(r'https://[a-z0-9-]+\.trycloudflare\.com', text)
if not urls:
    print('Tunnel URL not available yet')
    sys.exit(1)
base = urls[-1]
token = dotenv_values(root / '.private/meta-webhook.env')['BICONNECT_META_VERIFY_TOKEN']
results = []
try:
    with httpx.Client(timeout=25) as client:
        for label, value, expected in [('valid token', token, 200), ('wrong token', 'wrong', 403)]:
            r = client.get(base+'/bot/meta/webhook', params={'hub.mode':'subscribe','hub.verify_token':value,'hub.challenge':'987654321'})
            assert r.status_code == expected
            if expected == 200:
                assert r.text == '987654321' and r.headers['content-type'].startswith('text/plain')
            results.append(f'Public GET {label}: {r.status_code}')
        r = client.post(base+'/bot/meta/webhook', content=b'{}', headers={'X-Hub-Signature-256':'sha256='+'0'*64})
        assert r.status_code in (403,503)
        results.append(f'Public POST invalid signature: {r.status_code} (503 means real App Secret missing)')
        for path in ['/admin','/docs','/openapi.json','/payments','/']:
            r = client.get(base+path)
            assert r.status_code == 404
            results.append(f'Public {path}: 404')
except Exception as error:
    print('Public check failed: '+type(error).__name__+'; request details suppressed')
    sys.exit(1)
report = {'callback_url':base+'/bot/meta/webhook','results':results,'real_meta_post_verified':False}
(root / '.private/webhook-public-report.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
