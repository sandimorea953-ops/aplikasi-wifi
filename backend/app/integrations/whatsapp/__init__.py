"""Transport boundaries: mock has no network; Meta sending unconditionally disabled."""
import hashlib
import hmac
import re

class MockTransport:
    def deliver(self, reference):
        return 'MOCK-NOT-SENT-' + reference

class MetaTransport:
    def send(self, *args, **kwargs):
        raise RuntimeError('Meta outbound transport is disabled in this milestone')

def valid_meta_signature(body, signature, secret):
    if not re.fullmatch(r'sha256=[a-f0-9]{64}',signature):
        return False
    expected='sha256='+hmac.new(secret.encode(),body,hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected,signature)
