"""Native information-only pilot preflight. No permit issuer; disabled by default."""
import argparse,json,logging,re,sys
from pathlib import Path
BACKEND=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BACKEND))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--env-file',type=Path,default=BACKEND/'.env')
    p.add_argument('--permit',type=Path,required=True)
    p.add_argument('--worker',action='store_true',help='Requires fresh authorization and verified installed provider contract')
    p.add_argument('--approve-native-session',action='store_true')
    p.add_argument('--stop-file',type=Path,default=BACKEND/'.private/api-co-id-native.stop')
    args=p.parse_args()
    from app.core.config import Settings
    from app.integrations.whatsapp.api_co_id_native_pilot import load_permit,contract_gate,PendingProviderContract,NativeStore,NativeReader,NativePilotSender,run_native_worker,worker_lock
    config=Settings(_env_file=args.env_file);permit=load_permit(args.permit,config)
    contract=PendingProviderContract()
    contract_gate(config,contract,None)  # before client/store construction, GET or arming
    if not args.worker:print(json.dumps({'status':'NATIVE_PREFLIGHT_PASS','outbound':0}));return 0
    if not args.approve_native_session:raise RuntimeError('NATIVE_EXPLICIT_START_REQUIRED')
    if args.stop_file.exists():raise RuntimeError('NATIVE_STOP_FILE_PRESENT')
    logging.getLogger('httpx').setLevel(logging.WARNING);logging.getLogger('httpcore').setLevel(logging.WARNING)
    with worker_lock(BACKEND/'.private/api-co-id-polling.worker.lock'):
        store=NativeStore(BACKEND/'.private/api-co-id-native.sqlite',config)
        sender=NativePilotSender(config,permit,store,contract)
        reader=NativeReader(config,contract)
        run_native_worker(config,permit,store,reader,sender,stop_requested=args.stop_file.exists,on_ready=lambda info:print(json.dumps(info),flush=True))
        print(json.dumps({'state':'NATIVE_WORKER_STOPPED','reserved_budget':store.usage(permit)[0]}),flush=True)
    return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as error:
        from app.integrations.whatsapp.api_co_id import ProviderProblem
        reason=str(error) if type(error) is ProviderProblem and re.fullmatch(r'[A-Z0-9_]{1,128}',str(error)) else 'CHECK_PRIVATE_CONFIGURATION_AND_DURABLE_AUDIT'
        print(json.dumps({'status':'NATIVE_BLOCKED_OR_FAILED','reason':reason,'outbound':None,'reconcile_durable_audit':True}));raise SystemExit(2)
