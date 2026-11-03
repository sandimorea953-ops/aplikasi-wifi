"""No database, no credentials, no sockets. Documentation-shaped synthetic fixtures only."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.core.config import Settings
from app.services.ruijie_readiness import readiness

if __name__=='__main__':
    # Explicitly avoid loading local .env or process credentials for this demonstration.
    config=Settings.model_construct()
    result=readiness(config)
    assert result['flags']['live_transport_enabled'] is False
    assert result['reconciliation']['writes']==0
    print(json.dumps(result,indent=2))
