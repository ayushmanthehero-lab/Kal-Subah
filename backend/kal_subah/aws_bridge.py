"""Vercel production -> OIDC -> one private Lambda. No long-lived AWS secrets."""
from contextvars import ContextVar
from datetime import datetime, timezone, timedelta
import hashlib
import json
import logging
import os
import re
import threading
import time

identity=ContextVar("vercel_identity",default="")
_lock=threading.Lock()
_client={}
_cache={}
REGION="ap-south-1"


def configured():
    return bool(os.getenv("KS_AWS_ROLE_ARN") and os.getenv("KS_AWS_QUERY_FUNCTION"))


def client():
    import boto3
    from botocore import UNSIGNED
    from botocore.config import Config
    token=identity.get() or os.environ.get("VERCEL_OIDC_TOKEN","")
    if not token:
        raise RuntimeError("Missing Vercel identity")
    role=os.environ["KS_AWS_ROLE_ARN"]
    key=(role,hashlib.sha256(token.encode()).digest())
    with _lock:
        if _client.get("key")==key and time.monotonic()<_client["expires"]:
            return _client["lambda"]
        cfg=dict(connect_timeout=2,retries={"total_max_attempts":1})
        sts=boto3.client("sts",region_name=REGION,config=Config(signature_version=UNSIGNED,read_timeout=4,**cfg))
        response=sts.assume_role_with_web_identity(RoleArn=role,RoleSessionName="kal-subah-vercel",
                                                  WebIdentityToken=token,DurationSeconds=900)
        c=response["Credentials"]
        target=boto3.client("lambda",region_name=REGION,config=Config(read_timeout=29,**cfg),
                            aws_access_key_id=c["AccessKeyId"],aws_secret_access_key=c["SecretAccessKey"],
                            aws_session_token=c["SessionToken"])
        _client.update(key=key,expires=time.monotonic()+600,**{"lambda":target})
        return target


def call(op,**args):
    if not configured():
        return {}
    name=os.environ["KS_AWS_QUERY_FUNCTION"]
    key=(name,op,args.get("sid"))
    if op!="question":
        expires,value=_cache.get(key,(0,{}))
        if expires>time.monotonic():
            return value
    try:
        response=client().invoke(FunctionName=name,InvocationType="RequestResponse",
                                 Payload=json.dumps(dict(op=op,**args)).encode())
        stream=response["Payload"]
        try:
            if response.get("FunctionError"):
                raise ValueError("Query failed")
            result=json.loads(stream.read())
        finally:
            stream.close()
        if not isinstance(result,dict):
            raise ValueError("Unexpected response")
    except Exception as exc:
        logging.getLogger(__name__).warning("AWS query %s failed (%s)",op,type(exc).__name__)
        result={}
    if op!="question":
        _cache[key]=(time.monotonic()+(60 if result else 15),result)
    return result


def status():
    data=call("status")
    if data.get("schema")==1 and all(isinstance(data.get(k),dict) for k in ("limits","used")):
        return data
    return {}


def features():
    data=status()
    if not data:
        partial=bool(os.getenv("KS_AWS_ROLE_ARN") or os.getenv("KS_AWS_QUERY_FUNCTION"))
        return {"aws_pipeline":"unavailable" if partial else "not_configured"}
    limits=data["limits"]
    return dict(aws_pipeline="connected",bedrock=limits["questions"]>0,auto_ergo=limits["documents"]>0,
                bedrock_auth_mode="Lambda execution role",bedrock_model=data["model"],
                ocr=limits["pages"]>0,scheduled_checks=data["monitor"])


def feed(sid):
    row=call("feed",sid=sid).get("feed")
    if not row or row.get("school_id")!=sid:
        return None
    age=datetime.now(timezone.utc)-datetime.fromisoformat(row["at"])
    if not timedelta(minutes=-5)<=age<=timedelta(hours=2):
        return dict(row,status="stale",events=[],plans=[],hours=[])
    return row


def snapshot(network,sid,grade):
    if not configured() or (sid!="mams-delhi" and (sid not in network.sites or network.options(sid,grade))):
        return None
    from .public_review import verified
    school=feed(sid)
    if not school:
        return None
    info=dict(school)
    events=[e for e in school["events"] if e["grade"]==grade]
    for k in ("hours","plans"):
        info[k]=[p for p in school.get(k,[]) if grade in p["grades"]]
    if sid=="mams-delhi" or network.sites[sid].get("authority")=="delhi-doe":
        authority=feed("delhi-doe") or {}
        state=authority.get("status","unavailable")
        info["authority"]="finished" if state=="scanned" else state
        if state=="scanned" and info["status"] in ("scanned","partial"):
            events.extend(e for e in authority["events"] if e["grade"]==grade)
    info["events"]=verified([dict(e,grades=[grade]) for e in events])
    return info


_HINTS={"hours":"usual school hours","timing":"what time","changes":"revised timings","exam":"exam",
        "holidays":"holidays","sources":"official sources","announcements":"circulars","weekly":"class timetable",
        "next_school_day":"next school day","meeting":"parent teacher meeting","attendance":"","other":""}
_DAYS={"today":"today","tomorrow":"tomorrow","day_after_tomorrow":"day after tomorrow","as_asked":""}


def answer(service,payload,resolve):
    from .grounded import anonymize
    from .parent_answers import topic_for
    from .bedrock_ai import scrub_sensitive
    question=payload["question"]
    data=status()
    if not data or data["limits"]["questions"]<=0:
        return resolve(service,payload)
    cleaned=anonymize(question,payload.get("profiles") or [])
    routed=call("question",question=scrub_sensitive(cleaned)) if len(cleaned)<=240 else {}
    intent,day=routed.get("intent"),routed.get("day")
    if routed.get("state")!="ok" or intent not in _HINTS or day not in _DAYS or intent=="other":
        result=resolve(service,payload)
        if routed.get("state")=="limit":
            result["fallback_reason"]="Today's Bedrock question allowance is used up. Checked the available records directly."
        elif routed.get("state")=="unavailable" or not routed:
            result["fallback_reason"]="Used the available school records directly. No valid Bedrock interpretation was available."
            result["ai_fallback"]=True
        return result
    hints=[]
    if topic_for(question)=="attendance":
        hints.append(_HINTS[intent])
    if not re.search(r"\b(?:today|tomorrow|kal|aaj|yesterday|next|this|\w+day|20\d\d|\d{1,2}[./-]\d{1,2}|jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*)\b",question,re.I):
        hints.append(_DAYS[day])
    result=resolve(service,dict(payload,question=" ".join([question,*hints]).strip()))
    result["bedrock_intent"]=True
    if "question" in result:
        result["question"]=question
    return result

