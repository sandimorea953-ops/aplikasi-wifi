"""Synthetic contract tests; never sends WhatsApp or prints secrets/query strings."""
import hashlib
import hmac
import json
import secrets
import tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from run_webhook_receive_only import create_app

def run():
    token, secret = secrets.token_urlsafe(48), secrets.token_urlsafe(48)
    results = []
    with tempfile.TemporaryDirectory() as directory:
        app = create_app(secret, token, Path(directory) / 'test.sqlite3')
        with TestClient(app, client=('127.0.0.1', 12345)) as client:
            query = {'hub.mode': 'subscribe', 'hub.verify_token': token, 'hub.challenge': '123456789'}
            response = client.get('/bot/meta/webhook', params=query)
            assert response.status_code == 200 and response.text == '123456789'
            assert response.headers['content-type'].startswith('text/plain')
            results.append('GET valid: 200 text/plain; challenge exact')
            query['hub.verify_token'] = 'wrong'
            assert client.get('/bot/meta/webhook', params=query).status_code == 403
            results.append('GET wrong token: 403')
            body = json.dumps({'object':'whatsapp_business_account','entry':[{'changes':[{'field':'messages','value':{'messages':[{'id':'synthetic-webhook-test','type':'text','text':{'body':'test'}}]}}]}]}).encode()
            signature = 'sha256=' + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
            for label, content, headers in [('missing', body, {}), ('invalid', body, {'X-Hub-Signature-256':'sha256='+'0'*64}), ('tampered', body+b' ', {'X-Hub-Signature-256':signature})]:
                assert client.post('/bot/meta/webhook', content=content, headers=headers).status_code == 403
                results.append('POST '+label+' signature: 403')
            for _ in range(2):
                response = client.post('/bot/meta/webhook', content=body, headers={'X-Hub-Signature-256':signature})
                assert response.status_code == 200 and response.json()['outbound_enabled'] is False
            from sqlalchemy import select, func
            from app.db.models import MetaInbox
            with app.state.session_factory() as session:
                assert session.scalar(select(func.count()).select_from(MetaInbox)) == 1
            results.append('POST valid + replay: 200; one inbox row; outbound_enabled=false')
            for path in ['/admin','/docs','/openapi.json','/health','/bot/simulate','/payments','/']:
                assert client.get(path).status_code == 404
            results.append('Other routes including admin/docs/payments: 404')
        app.state.db_engine.dispose()
    print(json.dumps(results, indent=2))

if __name__ == '__main__':
    run()
