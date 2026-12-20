"""CloudFormation for private school jobs behind the parent-only Vercel project."""
REGION="ap-south-1"
TEAM="solo-0e97"
PROJECT="kal-subah-winter"
STACK="kal-subah-vercel"
ASSETS="kal-subah-build"


def ref(name):
    return {"Ref":name}


def attr(name,key="Arn"):
    return {"Fn::GetAtt":[name,key]}


def sub(value):
    return {"Fn::Sub":value}


def resource(kind,**properties):
    return {"Type":"AWS::"+kind,"Properties":properties}


def bucket():
    return resource("S3::Bucket",
        PublicAccessBlockConfiguration=dict(BlockPublicAcls=True,BlockPublicPolicy=True,IgnorePublicAcls=True,RestrictPublicBuckets=True),
        OwnershipControls={"Rules":[{"ObjectOwnership":"BucketOwnerEnforced"}]},
        BucketEncryption={"ServerSideEncryptionConfiguration":[{"ServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]},
        LifecycleConfiguration={"Rules":[dict(Id="expire",Status="Enabled",ExpirationInDays=30,
            AbortIncompleteMultipartUpload={"DaysAfterInitiation":1})]})


def output(value):
    return {"Value":value}


def assets():
    packages=bucket()
    # CloudFormation may need the current archive for rollback or replacement.
    del packages["Properties"]["LifecycleConfiguration"]
    return dict(Resources={"Packages":packages},Outputs={"Bucket":output(ref("Packages"))})


def allow(actions,resources,**extra):
    return dict(Effect="Allow",Action=actions,Resource=resources,**extra)


def policy(statements):
    return dict(Version="2012-10-17",Statement=statements)


def role(trust,statements,logs=False):
    obj=resource("IAM::Role",AssumeRolePolicyDocument=policy([trust]),
                 Policies=[dict(PolicyName="KalSubah",PolicyDocument=policy(statements))])
    if logs:
        obj["Properties"]["ManagedPolicyArns"]=["arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"]
    return obj


def pipeline(package,key,questions=20,documents=8,pages=30,paused=False,existing=False):
    if paused:
        questions=documents=pages=0
    monitor="DISABLED" if paused else "ENABLED"
    resources={
        "Feed":bucket(),
        "Counters":resource("DynamoDB::Table",BillingMode="PAY_PER_REQUEST",
             AttributeDefinitions=[dict(AttributeName="pk",AttributeType="S")],KeySchema=[dict(AttributeName="pk",KeyType="HASH")],
             TimeToLiveSpecification=dict(AttributeName="expiresAt",Enabled=True)),
        "Dead":resource("SQS::Queue",SqsManagedSseEnabled=True,MessageRetentionPeriod=1209600),
        "Queue":resource("SQS::Queue",SqsManagedSseEnabled=True,VisibilityTimeout=5400,MessageRetentionPeriod=172800,
                         RedrivePolicy=dict(deadLetterTargetArn=attr("Dead"),maxReceiveCount=3)),
        "FailureAlarm":resource("CloudWatch::Alarm",Namespace="AWS/SQS",MetricName="ApproximateNumberOfMessagesVisible",
            Dimensions=[dict(Name="QueueName",Value=attr("Dead","QueueName"))],Statistic="Maximum",Period=300,
            EvaluationPeriods=1,Threshold=1,ComparisonOperator="GreaterThanOrEqualToThreshold",TreatMissingData="notBreaching")
    }
    invoke=dict(Effect="Allow",Principal={"Service":"lambda.amazonaws.com"},Action="sts:AssumeRole")
    env=dict(FEED_BUCKET=ref("Feed"),BUDGET_TABLE=ref("Counters"),MONITOR=monitor,
             QUESTION_LIMIT=str(questions),DOCUMENT_LIMIT=str(documents),OCR_LIMIT=str(pages))
    bedrock=allow("bedrock:InvokeModel",[
        sub("arn:aws:bedrock:${AWS::Region}:${AWS::AccountId}:inference-profile/global.amazon.ergo-1.0"),
        "arn:aws:bedrock:*::foundation-model/amazon.ergo-1.0",
        "arn:aws:bedrock:::foundation-model/amazon.ergo-1.0",
        sub("arn:aws:bedrock:${AWS::Region}:${AWS::AccountId}:project/default")])
    for name in ("Query","Worker"):
        worker=name=="Worker"
        permissions=[allow(["dynamodb:UpdateItem","dynamodb:GetItem"],attr("Counters")),
                     allow("s3:ListBucket",attr("Feed"))]
        if (worker and documents) or (not worker and questions):
            permissions.append(bedrock)
        variables=env.copy()
        if worker:
            variables.update(WORK_QUEUE=ref("Queue"),MAX_DOCUMENTS="24")
            permissions.extend([allow(["s3:GetObject","s3:PutObject"],sub("${Feed.Arn}/*")),
                   allow(["sqs:ReceiveMessage","sqs:DeleteMessage","sqs:GetQueueAttributes","sqs:SendMessage"],attr("Queue"))])
            if pages:
                permissions.append(allow(["textract:StartDocumentTextDetection","textract:GetDocumentTextDetection"],"*"))
        else:
            permissions.append(allow("s3:GetObject",sub("${Feed.Arn}/feeds/*")))
        resources[name+"Role"]=role(invoke,permissions,logs=True)
        resources[name]=resource("Lambda::Function",Code=dict(S3Bucket=package,S3Key=key),Role=attr(name+"Role"),
              Handler="kal_subah.aws_jobs."+name.lower(),Runtime="python3.12",Architectures=["x86_64"],
              MemorySize=1024 if worker else 512,Timeout=900 if worker else 32,Environment={"Variables":variables})
        resources[name+"Logs"]=resource("Logs::LogGroup",LogGroupName=sub("/aws/lambda/${"+name+"}"),RetentionInDays=14)
    resources["Tasks"]=resource("Lambda::EventSourceMapping",FunctionName=ref("Worker"),EventSourceArn=attr("Queue"),
                     BatchSize=1,Enabled=not paused,ScalingConfig={"MaximumConcurrency":2},
                     FunctionResponseTypes=["ReportBatchItemFailures"])
    resources["Tasks"]["DependsOn"]="WorkerLogs"
    resources["Timer"]=resource("Events::Rule",ScheduleExpression="rate(1 hour)",State=monitor,
                     Targets=[dict(Arn=attr("Queue"),Id="ScanSchools",Input='{"op":"cycle"}')])
    grant=allow("sqs:SendMessage",attr("Queue"),Principal={"Service":"events.amazonaws.com"},
                Condition={"ArnEquals":{"aws:SourceArn":attr("Timer")}})
    resources["Delivery"]=resource("SQS::QueuePolicy",Queues=[ref("Queue")],PolicyDocument=policy([grant]))
    issuer="oidc.vercel.com/"+TEAM
    audience="https://vercel.com/"+TEAM
    if existing:
        provider=sub("arn:aws:iam::${AWS::AccountId}:oidc-provider/"+issuer)
    else:
        resources["Provider"]=resource("IAM::OIDCProvider",Url="https://"+issuer,ClientIdList=[audience])
        provider=ref("Provider")
    scope={issuer+":aud":audience,issuer+":sub":f"owner:{TEAM}:project:{PROJECT}:environment:production"}
    trust=dict(Principal={"Federated":provider},Effect="Allow",Action="sts:AssumeRoleWithWebIdentity",
               Condition={"StringEquals":scope})
    resources["Vercel"]=role(trust,[allow("lambda:InvokeFunction",attr("Query"))])
    return dict(Description="Kal Subah public school pipeline. Private Lambda access via Vercel OIDC.",
                Resources=resources,Outputs=dict(VercelRole=output(attr("Vercel")),QueryFunction=output(ref("Query")),
                 WorkQueue=output(ref("Queue")),FailedJobs=output(ref("Dead")),FeedBucket=output(ref("Feed")),
                 WorkerFunction=output(ref("Worker")),ProviderMode=output("external" if existing else "managed"),
                 PackageBucket=output(package),PackageKey=output(key)))

