"""Explicitly approved, bounded Quick Tunnel for an already isolated receiver.

No approval issuer. Does not create/enable provider webhooks or start senders.
"""
import argparse,hashlib,hmac,json,os,subprocess,sys,threading,time
from datetime import datetime,timezone
from pathlib import Path
BACKEND=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BACKEND))
from scripts.native_webhook_ops import private_path,safe_probe
from scripts.run_api_co_id_https import ChildJob,URL_RE,write_status

def read_public_approval(path,config):
    try:
        raw=private_path(path).read_bytes()
        if len(raw)>8192:raise ValueError()
        envelope=json.loads(raw)
        if set(envelope)!={'approval','signature'}:raise ValueError()
        item=envelope['approval']
        if set(item)!={'id','starts_at','expires_at','approval_reference','origin','purpose'}:raise ValueError()
        canonical=json.dumps(item,sort_keys=True,separators=(',',':')).encode()
        signature=hmac.new(config.api_co_id_queue_key.get_secret_value().encode(),b'native-public-v1:'+canonical,hashlib.sha256).hexdigest()
        if not hmac.compare_digest(envelope['signature'],signature):raise ValueError()
        start=datetime.fromisoformat(item['starts_at']);end=datetime.fromisoformat(item['expires_at'])
        if start.tzinfo is None or end.tzinfo is None or not 0<(end-start).total_seconds()<=1200:raise ValueError()
        if not start<=datetime.now(timezone.utc)<end:raise ValueError()
        if not item['id'] or item['origin']!='http://127.0.0.1:8792' or item['purpose']!='NATIVE_WEBHOOK_CAPTURE_ONLY':raise ValueError()
        if not config.api_co_id_approval_reference or item['approval_reference']!=config.api_co_id_approval_reference:raise ValueError()
        return item
    except Exception:raise ValueError('PUBLIC_APPROVAL_INVALID') from None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--approve-public-session',action='store_true')
    p.add_argument('--approval',type=Path,required=True);p.add_argument('--session-dir',type=Path,required=True)
    p.add_argument('--env-file',type=Path,default=BACKEND/'.env')
    p.add_argument('--cloudflared',type=Path,default=Path(r'C:\Program Files (x86)\cloudflared\cloudflared.exe'))
    a=p.parse_args()
    if not a.approve_public_session:raise ValueError('PUBLIC_APPROVAL_REQUIRED')
    from app.core.config import Settings
    approval=read_public_approval(a.approval,Settings(_env_file=a.env_file))
    directory=private_path(a.session_dir)
    if directory.exists():raise ValueError('FRESH_SESSION_DIRECTORY_REQUIRED')
    if not a.cloudflared.is_file():raise ValueError('CLOUDFLARED_MISSING')
    local=safe_probe(approval['origin'])
    directory.mkdir(parents=True)
    cfg=directory/'cloudflared.yml';cfg.write_text('{}\n',encoding='utf-8')
    # Whitelist OS plumbing only: no inherited API/Cloudflare/provider secrets.
    env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','TEMP','TMP','PATH','COMSPEC','PATHEXT'}}
    child=None;job=None
    state={'kind':'BICONNECT_NATIVE_HTTPS','approval_id':approval['id'],'status':'STARTING','local_http':local,
        'expires_at':approval['expires_at'],'sender_started':False,'listener_owned':False}
    observed={}
    try:
        child=subprocess.Popen([str(a.cloudflared),'tunnel','--config',str(cfg),'--no-autoupdate','--metrics','127.0.0.1:0','--url',approval['origin']],
            stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',env=env,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        job=ChildJob(child)
        def consume():
            for line in child.stdout:
                match=URL_RE.search(line)
                if match:observed['url']=match.group(0)
        threading.Thread(target=consume,daemon=True).start()
        ready=False
        while datetime.now(timezone.utc)<datetime.fromisoformat(approval['expires_at']) and not (directory/'stop.request').exists():
            if child.poll() is not None:raise ValueError('TUNNEL_EXITED')
            if not ready and observed.get('url'):
                try:state['public_http']=safe_probe(observed['url'])
                except Exception:time.sleep(1);continue
                state.update(status='HTTPS_VERIFIED',origin_public=observed['url'],cloudflared_pid=child.pid)
                write_status(directory,state);print(json.dumps(state),flush=True);ready=True
            time.sleep(.5)
        return 0 if ready else 2
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            try:child.wait(10)
            except subprocess.TimeoutExpired:child.kill();child.wait(5)
        if job is not None:job.close()
        state['status']='STOPPED';write_status(directory,state)

if __name__=='__main__':
    try:raise SystemExit(main())
    except KeyboardInterrupt:raise SystemExit(0)
    except Exception:print('{"status":"BLOCKED","code":"PUBLIC_SESSION_SCOPE_OR_HEALTH_INVALID"}');raise SystemExit(2)
