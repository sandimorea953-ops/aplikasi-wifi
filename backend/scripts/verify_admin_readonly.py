"""Smoke-test real development DB through admin API; no writes or fixture data."""
from pathlib import Path
import secrets
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select,func
from app.core.config import Settings
from app.core.admin_auth import hash_admin_password
from app.db.models import Order,Payment,MockHotspotVoucher,MockProvisioningRequest,MockCredentialDelivery
from app.main import create_app

def main():
    config=Settings()
    if config.environment != 'development' or not config.database_url:
        print('Development database configuration required; credentials omitted.');return 1
    password=secrets.token_urlsafe(24)
    app=create_app(config.model_copy(update={'admin_enabled':True,'admin_username':'local-verification',
        'admin_password_hash':SecretStr(hash_admin_password(password))}))
    models=[Order,Payment,MockHotspotVoucher,MockProvisioningRequest,MockCredentialDelivery]
    def counts():
        with app.state.session_factory() as session:
            return [session.scalar(select(func.count()).select_from(model)) for model in models]
    try:
        with TestClient(app,client=('127.0.0.1',50001)) as client:
            before=counts()
            for path in ['/health','/packages','/docs']:
                assert client.get(path).status_code==200
            for path in ['/me','/settings','/overview','/orders','/payments','/vouchers','/vouchers?mode=PRODUCTION','/provisioning-jobs','/deliveries','/packages']:
                response=client.get('/admin'+path,auth=('local-verification',password))
                assert response.status_code==200
                assert response.headers['cache-control']=='no-store'
            assert counts()==before
        print('Real development DB: 13 GET checks passed; operational row counts unchanged; no credentials printed.')
        return 0
    except Exception:
        print('Read-only verification failed; connection details and payloads omitted.');return 1

if __name__=='__main__':raise SystemExit(main())
