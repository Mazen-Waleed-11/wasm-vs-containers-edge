"""
AWS Lambda — WVC results processor  (runtime: Python 3.12, handler: lambda_function.lambda_handler)

Trigger : S3 "ObjectCreated" on  s3://<DATA_BUCKET>/raw/   suffix .csv
Action  : re-reads ALL raw CSVs, preprocesses + aggregates them (wvc_stats.py), then writes
            s3://<DATA_BUCKET>/processed/summary.json   (full statistics)
            s3://<DATA_BUCKET>/processed/derived.csv    (flat table for the report)
            s3://<DASHBOARD_BUCKET>/summary.json        (feeds the live dashboard)
Env vars: DASHBOARD_BUCKET (optional)
IAM     : s3:GetObject + s3:ListBucket on the data bucket, s3:PutObject on both buckets,
          plus AWSLambdaBasicExecutionRole (CloudWatch Logs).
"""
import json, os, time, urllib.parse
import boto3
import wvc_stats

s3 = boto3.client("s3")


def lambda_handler(event, context):
    t0 = time.time()
    rec = event["Records"][0]["s3"]
    bucket = rec["bucket"]["name"]
    trigger_key = urllib.parse.unquote_plus(rec["object"]["key"])

    texts, keys = [], []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="raw/"):
        for o in page.get("Contents", []):
            if o["Key"].endswith(".csv"):
                keys.append(o["Key"])
                texts.append(s3.get_object(Bucket=bucket, Key=o["Key"])["Body"].read().decode())

    summary = wvc_stats.summarize(wvc_stats.load_rows(texts))
    summary["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    summary["source_files"] = keys
    summary["trigger"] = trigger_key
    body = json.dumps(summary, default=lambda o: None).encode()

    s3.put_object(Bucket=bucket, Key="processed/summary.json", Body=body, ContentType="application/json")
    s3.put_object(Bucket=bucket, Key="processed/derived.csv",
                  Body=wvc_stats.to_flat_csv(summary).encode(), ContentType="text/csv")
    dash = os.environ.get("DASHBOARD_BUCKET")
    if dash:
        s3.put_object(Bucket=dash, Key="summary.json", Body=body, ContentType="application/json",
                      CacheControl="no-cache")
    msg = {"files": len(keys), "rows": summary["preprocessing"]["rows_in"],
           "failed": summary["preprocessing"]["failed_invocations"],
           "outliers": summary["preprocessing"]["outliers_removed"], "seconds": round(time.time() - t0, 2)}
    print("WVC-PROCESSED", json.dumps(msg))  # visible in CloudWatch Logs = evidence for the report
    return msg
