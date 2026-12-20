"""No credentials or external calls. Public-only fixtures and stubbed AWS clients."""
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import json
import sys
import pytest
from botocore.exceptions import ClientError
from kal_subah import aws_jobs as j, aws_bridge as b, bedrock_ai
from kal_subah.settings import Settings
from test_connectors import school_page, row, response, fake_fetch, MAMS as LISTING

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts"))
import aws_infra as infra


@pytest.fixture
def aws(monkeypatch):
    for key,val in (("DOCUMENT_LIMIT","8"),("QUESTION_LIMIT","20"),("OCR_LIMIT","30"),("MONITOR","ENABLED")):
        monkeypatch.setenv(key,val)
    client=Mock(config=Settings(aws=True,bedrock_region="ap-south-1",bedrock_model_id=j.MODEL),bucket="private")
    objects={}
    client.read.side_effect=objects.get
    client.put.side_effect=lambda key,data,*args:objects.__setitem__(key,data)
    client.storage=objects
    client.reserve.return_value=True
    monkeypatch.setattr(j,"Resources",lambda **opts:client)
    monkeypatch.setattr(j,"now",lambda:datetime(2026,12,20,15,0,tzinfo=j.IST))
    monkeypatch.setattr(j,"converse_bedrock",Mock(side_effect=AssertionError("Unexpected inference")))
    monkeypatch.setattr(bedrock_ai,"converse_bedrock",Mock(side_effect=AssertionError("Unexpected inference")))
    return client


def test_document_flow(aws,monkeypatch):
    home="https://dpsrkp.net/"
    line="Class VI exams will take place on 21 May 2026."
    fetch=fake_fetch({home:'<a href="academic">Academic Calendar</a><a href="/login/notices">Private</a>',
        home+"academic":'<a href="term.pdf">Exam date sheet</a>',
        home+"category/notices/":"<p>Notices</p>",home+"calendar/":"<h1>School calendar</h1>",
        home+"category/cbse-circulars/":"<p>Notices</p>",home+"term.pdf":response(home+"term.pdf",b"pdf","application/pdf")})
    monkeypatch.setattr(j,"extract_text",lambda *a:("[Page 1]\n"+line,1))
    model=Mock(return_value=('{"events":[]}',{}))
    monkeypatch.setattr(bedrock_ai,"converse_bedrock",model)
    result=j.scan(aws,"dps-rkp",None,fetch)
    assert result["documents"]>=1 and result["ergo"]==1
    assert [(e["kind"],e["grade"]) for e in result["events"]]==[("exam",6)]
    assert all("login" not in c.args[0] for c in fetch.call_args_list)
    assert aws.storage["originals/"+j.digest(b"pdf")]==b"pdf"
    assert j.query({"op":"feed","sid":"dps-rkp"},None)["feed"]==result
    j.scan(aws,"dps-rkp",None,fetch)
    model.assert_called_once()


def test_indexed_pdf(aws,monkeypatch):
    url="https://agrasenschool.com/admin/uploads/circulars/notice-1.pdf"
    text="[Page 1]\nMAHARAJA AGRASEN MODEL SCHOOL CD-BLOCK, PITAMPURA, DELHI Circular No. MAMS/2026-27/1 November 18, 2026 Dear Parents, On November 21, 2026, regular classes for grades IV to V will be suspended. Exams will be held as scheduled. Regards HOS"
    monkeypatch.setattr(j,"extract_text",lambda f,*a:(text if f.url==url else "[Page 1]\nSchool academic calendar without a confirmed event",1))
    monkeypatch.setenv("DOCUMENT_LIMIT","0")
    fetch=fake_fetch({LISTING:school_page(row(1)),url:response(url,b"test","application/pdf"),
                      j.ALMANAC:response(j.ALMANAC,b"cal","application/pdf")})
    result=j.scan(aws,"mams-delhi",None,fetch)
    assert result["documents"]==2 and result["ergo"]==0
    assert {e["grade"] for e in result["events"]}=={4,5}
    assert {e["kind"] for e in result["events"]}=={"closed","exam"}


def test_ocr_cache_and_private_results(aws,monkeypatch):
    pdf=response("https://dpsrkp.net/a.pdf",b"scanned","application/pdf")
    monkeypatch.setattr(j,"extract_text",lambda *a:("",2))
    aws.ocr.start_document_text_detection.return_value={"JobId":"job"}
    with pytest.raises(j.FetchError,match="processing"):
        j.read_original_aws(aws,pdf)
    aws.reserve.assert_called_once_with("pages",2)
    msg=aws.send.call_args.args[0]
    aws.ocr.get_document_text_detection.side_effect=[dict(JobStatus="IN_PROGRESS"),
        dict(JobStatus="SUCCEEDED",Blocks=[dict(BlockType="LINE",Page=1,Text="Class VI exams will take place on 21 May 2026.")],NextToken="second"),
        dict(JobStatus="SUCCEEDED",Blocks=[dict(BlockType="LINE",Page=2,Text="Second")])]
    j.poll(aws,msg)
    assert aws.send.call_args.args[0]["attempt"]==1
    j.poll(aws,msg)
    text,_,ocr=j.read_original_aws(aws,pdf)
    assert ocr and "[Page 2]\nSecond" in text
    aws.ocr.start_document_text_detection.assert_called_once()
    monkeypatch.setattr(j,"ergo",Mock(return_value=[{"kind":"closed"}]))
    doc=dict(url=pdf.url,digest=pdf.sha256,text=text,ocr=True)
    assert j.analysis(aws,doc)==([],True)
    assert j.analysis(aws,doc)==([],True)
    j.ergo.assert_called_once()
    assert any(value.get("needs_review") for k,value in aws.storage.items() if k.startswith("analysis/"))


def test_incomplete_ocr_never_used(aws):
    sha=j.digest(b"original")
    aws.storage["ocr/"+sha+".json"]={"job":"id"}
    aws.ocr.get_document_text_detection.return_value=dict(JobStatus="PARTIAL_SUCCESS")
    j.poll(aws,dict(sha=sha,job="id"))
    with pytest.raises(j.FetchError,match="review"):
        j.read_scan(aws,sha,"originals/"+sha,1)
    aws.reserve.assert_not_called()


def test_queue(aws):
    record=lambda op:dict(body=json.dumps({"op":op}),messageId=op)
    assert j.worker({"Records":[record("cycle"),record("other")]},None)=={"batchItemFailures":[{"itemIdentifier":"other"}]}
    assert {c.args[0]["sid"] for c in aws.send.call_args_list}==set(j.IDS)
    with pytest.raises(ValueError):
        j.query({"op":"feed","sid":"../originals"},None)
    with pytest.raises(ValueError):
        j.query({"op":"cycle"},None)


def test_atomic_allowance(monkeypatch):
    monkeypatch.setenv("OCR_LIMIT","30")
    fake=SimpleNamespace(ddb=Mock(),table="db")
    assert not j.Resources.reserve(fake,"pages",31)
    fake.ddb.update_item.assert_not_called()
    assert j.Resources.reserve(fake,"pages",4)
    params=fake.ddb.update_item.call_args.kwargs
    assert "ConditionExpression" in params and params["ExpressionAttributeValues"][":left"]["N"]=="26"
    fake.ddb.update_item.side_effect=ClientError({"Error":{"Code":"ConditionalCheckFailedException"}},"UpdateItem")
    assert not j.Resources.reserve(fake,"pages",4)


def test_query_constrained(aws,monkeypatch):
    model=Mock(return_value=('{"intent":"exam","day":"tomorrow"}',{}))
    monkeypatch.setattr(j,"converse_bedrock",model)
    data=dict(op="question",question="Kal exam hai?")
    assert j.query(data,None)==dict(state="ok",intent="exam",day="tomorrow")
    model.return_value=('{"intent":"exam","day":"tomorrow","answer":"School is closed"}',{})
    assert j.query(data,None)==dict(state="unavailable")
    aws.reserve.return_value=False
    assert j.query(data,None)==dict(state="limit")
    assert model.call_count==2


def test_bridge_minimizes_user_data(monkeypatch):
    payload=dict(question="Aru, pariksha kab hai? person@example.org",profiles=[dict(alias="Aru",grade=4,timetable={"days":[1]})])
    monkeypatch.setattr(b,"status",lambda:dict(limits={"questions":3}))
    remote=Mock(return_value=dict(state="ok",intent="exam",day="as_asked"))
    monkeypatch.setattr(b,"call",remote)
    result=b.answer(None,payload,lambda _,req:dict(routed=req["question"]))
    assert "exam" in result["routed"] and result["bedrock_intent"]
    assert "Aru" not in str(remote.call_args) and "person@" not in str(remote.call_args) and "timetable" not in str(remote.call_args)
    assert "exam" not in payload["question"][:15]


def test_bridge_filters_events_and_stale(monkeypatch):
    monkeypatch.setattr(b,"configured",lambda:True)
    now=datetime.now(j.IST)
    event=dict(day="2026-12-21",grade=4,kind="closed",quote="test",times=[])
    rows={sid:dict(school_id=sid,at=now.isoformat(),status="scanned",events=[event,dict(event,grade=9)],
                   plans=[dict(grades=[9])],hours=[dict(grades=[4])]) for sid in (j.MAMS,j.DOE)}
    rows[j.DOE].update(events=[dict(event,kind="physical",quote="conflict")])
    monkeypatch.setattr(b,"call",lambda op,sid:{"feed":rows[sid]})
    snap=b.snapshot(None,j.MAMS,4)
    assert snap["authority"]=="finished" and len(snap["events"])==2
    assert all(e["grade"]==4 and e["conflict"] for e in snap["events"])
    assert not snap["plans"] and snap["hours"]
    rows[j.MAMS]["at"]=(now-timedelta(hours=3)).isoformat()
    stale=b.snapshot(None,j.MAMS,4)
    assert stale["status"]=="stale" and not stale["events"] and not stale["hours"]


def test_oidc(monkeypatch):
    monkeypatch.setenv("KS_AWS_ROLE_ARN","role")
    monkeypatch.setenv("KS_AWS_QUERY_FUNCTION","query")
    monkeypatch.setattr(b,"_cache",{})
    monkeypatch.setattr(b,"_client",{})
    sts,fn=Mock(),Mock()
    sts.assume_role_with_web_identity.return_value={"Credentials":{"AccessKeyId":"a","SecretAccessKey":"b","SessionToken":"c"}}
    fn.invoke.return_value={"Payload":BytesIO(json.dumps(dict(schema=1,limits=dict(questions=2,documents=1,pages=1),
        used={},monitor=True,model=j.MODEL)).encode())}
    monkeypatch.setattr(j.boto3,"client",Mock(side_effect=[sts,fn]))
    marker=b.identity.set("opaque-oidc-fixture")
    try:
        assert b.features()["aws_pipeline"]=="connected" and b.features()["bedrock"]
        assert sts.assume_role_with_web_identity.call_args.kwargs["WebIdentityToken"]=="opaque-oidc-fixture"
        fn.invoke.assert_called_once()
    finally:
        b.identity.reset(marker)


def test_infra():
    doc=infra.pipeline("bucket","file.zip")
    res=doc["Resources"]
    assert res["Worker"]["Properties"]["Timeout"]*6<=res["Queue"]["Properties"]["VisibilityTimeout"]
    props=res["Vercel"]["Properties"]
    conditions=props["AssumeRolePolicyDocument"]["Statement"][0]["Condition"]["StringEquals"]
    assert conditions["oidc.vercel.com/solo-0e97:sub"]=="owner:solo-0e97:project:kal-subah-winter:environment:production"
    assert props["Policies"][0]["PolicyDocument"]["Statement"]==[infra.allow("lambda:InvokeFunction",infra.attr("Query"))]
    assert not any(r["Type"] in {"AWS::Lambda::Url","AWS::IAM::AccessKey"} for r in res.values())
    stopped=infra.pipeline("bucket","file.zip",paused=True,existing=True)["Resources"]
    assert "Provider" not in stopped and stopped["Timer"]["Properties"]["State"]=="DISABLED"
    assert not stopped["Tasks"]["Properties"]["Enabled"]
    assert "bedrock:InvokeModel" not in str(stopped) and "textract:" not in str(stopped)


def test_mams_model_supplement_still_requires_listing_match(aws,monkeypatch):
    url="https://agrasenschool.com/admin/uploads/circulars/notice-1.pdf"
    header="[Page 1]\nMAHARAJA AGRASEN MODEL SCHOOL CD-BLOCK, PITAMPURA, DELHI Circular No. MAMS/2026-27/1 November 18, 2026 Dear Parents. "
    quote="Class VI exams will take place on 21 November 2026."
    fetch=fake_fetch({LISTING:school_page(row(1)),url:response(url,b"test","application/pdf"),
                      j.ALMANAC:response(j.ALMANAC,b"cal","application/pdf")})
    monkeypatch.setattr(j,"extract_text",lambda f,*a:(header+quote if f.url==url else "[Page 1] Calendar reference listing without further dates",1))
    model=Mock(return_value=(json.dumps({"events":[dict(kind="exam",grades=[6],days=["2026-11-21"],quote=quote)]}),{}))
    monkeypatch.setattr(bedrock_ai,"converse_bedrock",model)
    result=j.scan(aws,j.MAMS,None,fetch)
    assert [(e["grade"],e["kind"]) for e in result["events"]]==[(6,"exam")]
    header=header.replace("November 18","November 16")
    assert j.scan(aws,j.MAMS,None,fetch)["events"]==[]


@pytest.mark.parametrize("external",[False,True])
def test_cli_bootstrap(monkeypatch,tmp_path,external):
    import deploy_aws as setup
    monkeypatch.setattr(sys,"argv",["deploy_aws.py","--deploy"])
    monkeypatch.setattr(setup.shutil,"which",lambda name:"aws")
    sample=tmp_path/"file.zip"
    sample.write_bytes(b"dummy package")
    monkeypatch.setattr(setup,"bundle",lambda folder:sample)
    deployed={}
    calls=[]
    def cli(*args,**kw):
        calls.append(args)
        service,action=args[:2]
        if service=="sts":
            return dict(Account="123456789012",Arn="arn:aws:iam::123456789012:user/test")
        if service=="iam":
            return {"ClientIDList":["https://vercel.com/solo-0e97"]} if external else None
        if action=="describe-stacks":
            if args[3] not in deployed:
                return None
            values=dict(Bucket="bucket",WorkerFunction="worker",QueryFunction="query",VercelRole="role",WorkQueue="queue")
            return dict(Stacks=[dict(StackStatus="CREATE_COMPLETE",Outputs=[dict(OutputKey=k,OutputValue=v) for k,v in values.items()])])
        if action=="deploy":
            deployed[args[3]]=json.loads(Path(args[5]).read_text())
        if service=="lambda":
            Path(args[-1]).write_text('{"monitor":true}')
        if action=="send-message":
            assert json.loads(Path(args[-1][7:]).read_text())=={"op":"cycle"}
        return {}
    monkeypatch.setattr(setup,"cli",cli)
    setup.run(tmp_path)
    assert ("Provider" in deployed[infra.STACK]["Resources"])!=external
    assert calls[-1][:2]==("sqs","send-message")
    assert len(deployed)==2

