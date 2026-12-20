"""Install or check the Vercel companion stack using AWS CLI v2 and Python."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile
from aws_infra import REGION, STACK, ASSETS, TEAM, assets, pipeline

ROOT=Path(__file__).resolve().parents[1]
PROFILE="kal-subah"
DEPS=["boto3>=1.42,<2","botocore[crt]>=1.42,<2","pydantic>=2.10,<3","pypdf>=6.21.4,<7","tzdata"]


def write(path,obj):
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=True),encoding="ascii")
    return "file://"+str(path)


def bundle(work):
    code=work/"lambda"
    code.mkdir()
    subprocess.run([sys.executable,"-m","pip","install","--disable-pip-version-check",
        "--platform","manylinux_2_28_x86_64","--platform","manylinux2014_x86_64",
        "--platform","manylinux_2_17_x86_64","--implementation","cp","--python-version","3.12",
        "--only-binary=:all:","--no-compile","--target",str(code),*DEPS],check=True)
    for name in ["pypdf","boto3","botocore","awscrt","pydantic","tzdata"]:
        if not (code/name).is_dir():
            raise SystemExit("Missing Linux dependency: "+name)
    for name in ("_awscrt*.so","pydantic_core/_pydantic_core*.so"):
        if not list(code.glob(name)):
            raise SystemExit("Missing Linux binary: "+name)
    source=ROOT/"backend"/"kal_subah"
    dest=code/"kal_subah"
    dest.mkdir()
    for path in source.iterdir():
        if path.suffix in {".py",".json"} and not path.is_symlink():
            shutil.copyfile(path,dest/path.name)
    package=work/"function.zip"
    with zipfile.ZipFile(package,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for path in sorted(code.rglob("*")):
            if path.is_file() and path.suffix!=".pyc" and not path.is_symlink():
                item=zipfile.ZipInfo(path.relative_to(code).as_posix())
                item.external_attr=0o100644<<16
                archive.writestr(item,path.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(package) as archive:
        if archive.testzip() or not {"kal_subah/aws_jobs.py","kal_subah/schools.json"}<=set(archive.namelist()):
            raise SystemExit("Invalid package")
        total=sum(f.file_size for f in archive.infolist())
        if total>=250*1024*1024:
            raise SystemExit("Lambda package too large")
    print("Verified Linux archive, unpacked bytes",total)
    return package


def cli(*args,optional=False,live=False):
    proc=subprocess.run(["aws","--region",REGION,"--profile",PROFILE,"--no-cli-pager","--output","json",*args],
                        stdout=None if live else subprocess.PIPE,stderr=None if live else subprocess.PIPE,
                        encoding="utf-8",errors="replace")
    if proc.returncode:
        if optional and any(word in (proc.stderr or "") for word in ("does not exist","NoSuchEntity")):
            return None
        raise SystemExit(proc.stderr or "AWS CLI operation failed. Check CloudFormation events.")
    return json.loads(proc.stdout) if proc.stdout and proc.stdout.strip() else {}


def outputs(stack=STACK,optional=False):
    data=cli("cloudformation","describe-stacks","--stack-name",stack,optional=optional)
    if not data:
        return {}
    row=data["Stacks"][0]
    if row["StackStatus"] not in ("CREATE_COMPLETE","UPDATE_COMPLETE","UPDATE_ROLLBACK_COMPLETE"):
        raise SystemExit("Review stack status in CloudFormation: "+row["StackStatus"])
    return {e["OutputKey"]:e["OutputValue"] for e in row["Outputs"]}


def deploy(work,name,template):
    path=work/(name+".json")
    write(path,template)
    cli("cloudformation","deploy","--stack-name",name,"--template-file",str(path),"--capabilities","CAPABILITY_IAM",
        "--no-fail-on-empty-changes",live=True)
    return outputs(name)


def query(work,target,**params):
    path=work/"query-output.json"
    result=cli("lambda","invoke","--function-name",target,"--payload",write(work/"query.json",params),
               "--cli-binary-format","raw-in-base64-out",str(path))
    data=json.loads(path.read_bytes())
    if result.get("FunctionError"):
        raise SystemExit("Lambda error: "+data.get("errorType","unknown")+" "+data.get("errorMessage","")[:300])
    return data


def run(work):
    global PROFILE
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    for mode in ["render","build","deploy","pause","check","scan","test-bedrock"]:
        group.add_argument("--"+mode,action="store_true")
    parser.add_argument("--profile",default="kal-subah")
    parser.add_argument("--existing-provider",action="store_true")
    parser.add_argument("--no-first-scan",action="store_true")
    for key,amount in [("questions",20),("documents",8),("pages",30)]:
        parser.add_argument("--"+key,type=int,default=amount)
    args=parser.parse_args()
    PROFILE=args.profile
    limits=[args.questions,args.documents,args.pages]
    if not all(0<=v<=10000 for v in limits):
        parser.error("Choose a daily limit between 0 and 10000")
    if args.render or args.build:
        out=ROOT/"aws-build"
        out.mkdir(exist_ok=True)
        write(out/"assets.json",assets())
        write(out/"pipeline.json",pipeline("replace-build-bucket","packages/replace.zip",*limits,existing=args.existing_provider))
        if args.build:
            shutil.copyfile(bundle(work),out/"function.zip")
        print("Offline templates for review in",out)
        return
    if not shutil.which("aws"):
        raise SystemExit("Install AWS CLI v2 and reopen PowerShell.")
    user=cli("sts","get-caller-identity")
    if user["Arn"].endswith(":root"):
        raise SystemExit("Choose your deployment profile instead of root.")
    print("Deploy account",user["Account"],REGION,"profile",PROFILE)
    out=outputs(optional=True)
    if not out and not args.deploy:
        raise SystemExit("Stack missing. Run --deploy first.")
    if args.deploy or args.pause:
        external=out.get("ProviderMode")=="external" if out else args.existing_provider
        if not out and not external:
            provider=cli("iam","get-open-id-connect-provider","--open-id-connect-provider-arn",
                         "arn:aws:iam::"+user["Account"]+":oidc-provider/oidc.vercel.com/"+TEAM,optional=True)
            if provider:
                if "https://vercel.com/"+TEAM not in provider["ClientIDList"]:
                    raise SystemExit("Existing team OIDC provider is missing the Vercel audience. See SETUP.md.")
                external=True
                print("Using the existing Vercel OIDC provider.")
        if args.pause:
            bucket,key=out["PackageBucket"],out["PackageKey"]
        else:
            package=bundle(work)
            bucket=deploy(work,ASSETS,assets())["Bucket"]
            key="packages/"+hashlib.sha256(package.read_bytes()).hexdigest()+".zip"
            cli("s3","cp",str(package),"s3://"+bucket+"/"+key,"--sse","AES256","--only-show-errors",live=True)
        out=deploy(work,STACK,pipeline(bucket,key,*limits,paused=args.pause,existing=external))
    print("KS_AWS_ROLE_ARN="+out["VercelRole"])
    print("KS_AWS_QUERY_FUNCTION="+out["QueryFunction"])
    print("Worker:",out["WorkerFunction"])
    target=out["QueryFunction"]
    status=query(work,target,op="status")
    print("Query status",json.dumps(status,indent=2))
    if args.scan or (args.deploy and not args.no_first_scan):
        if not status["monitor"]:
            raise SystemExit("Paused. Resume with --deploy first.")
        cli("sqs","send-message","--queue-url",out["WorkQueue"],"--message-body",write(work/"message.json",{"op":"cycle"}))
        print("Queued scan. Use --check again in a few minutes.")
    if args.test_bedrock:
        result=query(work,target,op="question",question="What time does school start tomorrow?")
        print("Bedrock probe:",result)
        if result.get("state")!="ok":
            raise SystemExit("Bedrock unavailable or allowance exhausted. Review Query logs.")
    if args.check:
        print("Private feed summaries")
        for sid in ("mams-delhi","delhi-doe","dps-rkp","dps-mathura-road","modern-barakhamba","dps-eok","dps-vv"):
            row=query(work,target,op="feed",sid=sid)["feed"] or {}
            print(sid,row.get("status","waiting"),row.get("at",""),"documents",row.get("documents",0),
                  "OCR",row.get("ocr",0),"Ergo",row.get("ergo",0),"issues",len(row.get("issues",[])))
        for label in ("WorkQueue","FailedJobs"):
            print(label,cli("sqs","get-queue-attributes","--queue-url",out[label],"--attribute-names",
                "ApproximateNumberOfMessages","ApproximateNumberOfMessagesNotVisible","ApproximateNumberOfMessagesDelayed")["Attributes"])


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="ksaws-") as folder:
        try:
            run(Path(folder))
        except subprocess.CalledProcessError as exc:
            raise SystemExit("Could not assemble the Linux dependencies. Check internet access to PyPI and use a current pip. See SETUP.md.") from exc

