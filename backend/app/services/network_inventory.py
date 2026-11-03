"""No app-level LIVE permit is issued in M3A. Failure never selects a fixture fallback."""
from fastapi import HTTPException
from app.integrations.ruijie_open_api.client import RuijieApiError
from app.integrations.ruijie_open_api.read_only_client import build_read_only_client
from app.integrations.ruijie_open_api.network_readers import RuijieNetworkInventoryReader


def read_network(config,kind,**params):
    client=None
    try:
        client=build_read_only_client(config) # LIVE requested => no permit => fail closed before any I/O.
        reader=RuijieNetworkInventoryReader(client)
        return reader.devices(**params) if kind=='devices' else reader.clients(**params)
    except RuijieApiError:
        raise HTTPException(503,'Ruijie read-only inventory unavailable; LIVE disabled or source not verified') from None
    finally:
        if client is not None:client.close()
