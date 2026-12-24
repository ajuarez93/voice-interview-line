"""GET /r/<token>: redirects to a short S3 presigned URL while the report link is valid.

A URL presigned with Lambda role credentials stops working when those credentials expire
(hours), so a 7-day presigned URL in the SMS would break. This link lasts the full 7 days.
"""
import re

import boto3
from botocore.config import Config

import runtime
from settings import env

GONE = {"statusCode": 404, "headers": {"content-type": "text/plain; charset=utf-8"},
        "body": "Este reporte ya no está disponible. / This report is no longer available."}


def handler(event, _context=None):
    match = re.fullmatch(r"/r/([A-Za-z0-9_-]{16,64})", event.get("rawPath", ""))
    key = runtime.deps().store.report_key(match.group(1)) if match else ""
    if not key:
        return GONE
    url = boto3.client("s3", config=Config(signature_version="s3v4")).generate_presigned_url(
        "get_object", Params={"Bucket": env("REPORT_BUCKET"), "Key": key}, ExpiresIn=900)
    return {"statusCode": 302, "headers": {"location": url, "cache-control": "no-store",
                                           "referrer-policy": "no-referrer"}}
