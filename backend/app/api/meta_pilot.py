"""Webhook-only ingress. Do not tunnel the main FastAPI/admin application."""
import asyncio,hmac
from fastapi import FastAPI,Request,HTTPException
from fastapi.responses import JSONResponse,PlainTextResponse
from sqlalchemy import create_engine,text,inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import SQLAlchemyError
from app.core.config import Settings
from app.integrations.whatsapp.pilot import authorize,PilotBlocked
from app.services.meta_pilot import ingest

PATH='/bot/meta/webhook'

def readiness(factory,config):
    authorize(config)
    with factory() as session:
        if config.environment!='test':
            forbidden={'orders','customers','bot_conversations','mock_hotspot_vouchers','hotspot_credentials','alembic_version'}
            if forbidden.intersection(inspect(session.connection()).get_table_names()):raise PilotBlocked('Pilot database must not contain operational/fixture tables')
        # Pilot-only revision, not the operational alembic_version.
        if session.execute(text('SELECT version_num FROM meta_pilot_alembic_version')).scalar_one()!='p0001':raise PilotBlocked('Pilot schema not ready')
        for table in ('contacts','events','outbox','budget'):session.execute(text('SELECT * FROM meta_pilot_'+table+' WHERE 1=0'))

def create_ingress(config=None,factory=None):
    config=config or Settings()
    application=FastAPI(title='BiConnect restricted Meta webhook',docs_url=None,redoc_url=None,openapi_url=None)
    application.state.settings=config
    application.state.pilot_factory=factory
    if factory is None and config.meta_provider_mode=='PILOT':
        authorize(config)
        engine=create_engine(config.meta_pilot_database_url.get_secret_value(),hide_parameters=True,pool_pre_ping=True,connect_args={'connect_timeout':3})
        application.state.pilot_engine=engine;application.state.pilot_factory=sessionmaker(engine,expire_on_commit=False)

    @application.exception_handler(PilotBlocked)
    async def blocked(request,error):return JSONResponse(status_code=503,content={'detail':'Meta pilot disabled or prerequisites incomplete'})

    @application.exception_handler(SQLAlchemyError)
    async def database_problem(request,error):return JSONResponse(status_code=503,content={'detail':'Pilot persistence unavailable; retry same provider event'})

    @application.middleware('http')
    async def private_headers(request,call_next):
        response=await call_next(request);response.headers['Cache-Control']='no-store';response.headers['X-Content-Type-Options']='nosniff';return response

    @application.get(PATH)
    def challenge(request:Request):
        authorize(config)
        token=request.query_params.get('hub.verify_token','')
        if request.query_params.get('hub.mode')!='subscribe' or not hmac.compare_digest(token.encode(),config.meta_verify_token.get_secret_value().encode()):raise HTTPException(403,'Webhook verification denied')
        value=request.query_params.get('hub.challenge','')
        if not value or len(value)>256:raise HTTPException(400,'Invalid challenge')
        return PlainTextResponse(value)

    @application.post(PATH)
    async def receive(request:Request):
        authorize(config)
        data=bytearray()
        try:
            async with asyncio.timeout(5):
                async for chunk in request.stream():
                    if len(data)+len(chunk)>65536:raise HTTPException(413,'Webhook too large')
                    data.extend(chunk)
        except TimeoutError:raise HTTPException(408,'Webhook body timeout') from None
        factory=application.state.pilot_factory
        if factory is None:raise PilotBlocked()
        # No outbound call or conversation processing in the HTTP request.
        from starlette.concurrency import run_in_threadpool
        def persist():
            with factory() as session:
                if session.bind.dialect.name=='postgresql':
                    session.execute(text("SET LOCAL lock_timeout='1s'"));session.execute(text("SET LOCAL statement_timeout='3s'"))
                return ingest(session,config,bytes(data),request.headers.get('X-Hub-Signature-256',''))
        return await run_in_threadpool(persist)
    return application
