"""Cedar release policy and anonymous Amazon S3 historical weather lookup."""
import csv
import io
from functools import lru_cache

POLICY="""permit(principal, action == Action::"publishConfirmed", resource)
when { context.confirmed && context.fresh && context.cited && context.matched };"""


def release(d):
    from cedarpy import is_authorized
    ctx=dict(confirmed=d["status"]=="confirmed",fresh=d["coverage"]["status"]=="fresh",
             cited=bool(d["evidence"]) and all(e.get("quote") and e.get("url","").startswith("https://") for e in d["evidence"]),
             matched=bool(d["applied_notice_ids"]))
    result=is_authorized({"principal":'Viewer::"parent"',"action":'Action::"publishConfirmed"',
                          "resource":'Answer::"school"',"context":ctx}, POLICY, [])
    permit=bool(result.allowed)
    if not permit and ctx["confirmed"]:
        d.update(status="unknown",attendance="unknown",headline="Confirmation withheld",
                 summary="The evidence does not meet the release policy.",start_time=None,
                 earliest_start=None,latest_end=None,online=None,exam=None,reasons=[])
    d["policy"]={"engine":"Cedar","permit":permit,"checks":ctx}
    return d


@lru_cache(maxsize=1)
def winter_records():
    import boto3
    from botocore import UNSIGNED
    from botocore.config import Config
    client=boto3.client("s3",region_name="us-east-1",config=Config(signature_version=UNSIGNED,
        connect_timeout=2,read_timeout=3,retries={"max_attempts":0}))
    rows={}
    diagnostics.clear()
    for station in ("42181099999","42182099999"):
        key="2024/"+station+".csv"
        try:
            data=client.get_object(Bucket="noaa-gsod-pds",Key=key)["Body"].read(400000)
            for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
                if row["STATION"]!=station or not (28<float(row["LATITUDE"])<29 and 76.7<float(row["LONGITUDE"])<77.7) or not row["DATE"].startswith("2024-01-"):
                    continue
                temp=float(row["MIN"].strip())
                if -90<temp<150:
                    rows[row["DATE"]]={"station":row["NAME"],"min_c":round((temp-32)*5/9,1),
                        "url":"https://noaa-gsod-pds.s3.amazonaws.com/"+key}
            if rows:
                return rows
            diagnostics.append("no_matching_rows")
        except Exception as exc:
            diagnostics.append(type(exc).__name__)
    # NOAA daily summaries station IN022023000 is New Delhi Palam.
    if not rows:
        key="csv/by_station/IN022023000.csv"
        try:
            data=client.get_object(Bucket="noaa-ghcn-pds",Key=key)["Body"].read(12000000)
            for r in csv.reader(io.StringIO(data.decode("utf-8-sig"))):
                if len(r)>=6 and r[0]=="IN022023000" and r[1].startswith("202401") and r[2]=="TMIN" and not r[5].strip():
                    temp=int(r[3])/10
                    if -50<temp<60:
                        rows["2024-01-"+r[1][6:8]]={"station":"New Delhi Palam","min_c":temp,
                            "url":"https://noaa-ghcn-pds.s3.amazonaws.com/"+key}
        except Exception as exc:
            diagnostics.append(type(exc).__name__)
    return rows

diagnostics=[]

