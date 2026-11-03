from fastapi import APIRouter,Depends,HTTPException
from app.api.bot import operator
from app.db.session import get_session
from app.core.local_runtime import validate_mock,database_readiness,LocalProblem

router=APIRouter()

@router.get('/readiness')
def readiness(config=Depends(operator),session=Depends(get_session)):
    try:
        validate_mock(config)
        revision=database_readiness(session)
    except LocalProblem as error:raise HTTPException(503,str(error)) from None
    return {'status':'ready','mode':'MOCK','schema_revision':revision,'real_outbound_enabled':False}
