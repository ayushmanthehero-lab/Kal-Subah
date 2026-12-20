"""Run fresh public checks without loading .env, reusing jobs or publishing anything."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import json
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))


def cloud():
    aws=shutil.which("aws") or "C:/Program Files/Amazon/AWSCLIV2/aws.exe"
    result={name:bool(shutil.which(name)) for name in ["sam","docker","node","vercel"]}
    result["aws"]=Path(aws).is_file()
    if not result["aws"]:
        return result
    def call(*args):
        try:
            r=subprocess.run([aws,*args,"--region","ap-south-1","--output","json","--no-cli-pager",
                              "--cli-connect-timeout","6","--cli-read-timeout","10"],
                             capture_output=True,timeout=30,env=dict(os.environ,AWS_MAX_ATTEMPTS="1"))
            if r.returncode==0:
                return json.loads(r.stdout)
            error=r.stderr.decode(errors="replace").lower()
            if "endpoint" in error or "connect" in error:
                return "Connection failed"
            if "denied" in error or "authorized" in error:
                return "Permission denied"
            return "Check AWS CLI sign-in and permissions"
        except (OSError,ValueError,subprocess.TimeoutExpired):
            return "AWS CLI unavailable or timed out"
    identity=call("sts","get-caller-identity","--query","length(Account)")
    result["sign_in"]="OK" if identity==12 else identity
    if identity==12:
        result["ses"]=call("sesv2","get-account","--query","{sending:SendingEnabled,production:ProductionAccessEnabled}")
        result["verified_email_count"]=call("sesv2","list-email-identities","--query","length(EmailIdentities[?SendingEnabled==\x60true\x60])")
    return result


def scan(service, key):
    from kal_subah.acquisition import FetchError
    try:
        service.check_source(key)
        error=None
    except FetchError as exc:
        error=str(exc)[:340]
    except Exception as exc:
        error=type(exc).__name__
    src=service.store.get("SOURCE",key)
    docs=[x for x in service.store.list("DOCUMENT") if x["source_id"]==key]
    gaps=src.get("collection_gaps",[])
    return dict(complete=not error and bool(src.get("last_success_at")),error=error,
                originals=len(docs),readable=sum(bool(d.get("text")) for d in docs),
                gaps=[{k:g[k] for k in ("position","error","url","alternate_url")
                       if k in g and (key=="mams-circulars" or "url" not in k)} for g in gaps])


def main():
    out=ROOT/"Parent_Check.json"
    report={"started":datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(),"location":"Mumbai",
            "purpose":"Readiness check only. No attendance advice or email delivery."}
    def save():
        out.write_text(json.dumps(report,indent=2),encoding="utf8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        os.environ.update(DATA_DIR=directory,STORE_BACKEND="sqlite",APP_ENV="local",VERCEL="",
            AWS_LAMBDA_FUNCTION_NAME="",AUTO_DRAFT_NOTICES="false",KAL_SUBAH_LOCAL_MONITOR="0",
            AUTO_MAMS_LEAVE="false",BEDROCK_MODEL_ID="",AWS_BEARER_TOKEN_BEDROCK="",EMAIL_FROM="",
            JOB_QUEUE_URL="")
        from kal_subah.service import get_service
        service=get_service()
        if service.config.aws or service.config.auto_draft or service.config.job_queue_url: raise RuntimeError("Local-only checks required")
        print("Checking AWS CLI and SES in Mumbai. No email will be sent.",flush=True)
        report["cloud"]=cloud()
        print(report["cloud"],flush=True)
        save()
        for key in ("mams-circulars","delhi-doe"):
            print("Downloading public notices for",key,"- this can take several minutes.",flush=True)
            row=report[key]=scan(service,key)
            save()
            print(key, row["originals"],"originals.",row["error"] or "Scan completed.",flush=True)
            for g in row["gaps"]:
                print("Missing or unreadable:",g.get("url",g["position"]),g["error"])
                if "alternate_url" in g:
                    print("Other listing with same number and date:",g["alternate_url"])
        report["finished"]=datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()
        save()
        print("Report saved to",out)


if __name__=="__main__":
    main()

