#!/usr/bin/env python3
"""Upload the frontend to its private S3 origin and invalidate CloudFront."""
from __future__ import annotations

import json
import mimetypes
import uuid

from aws_common import ROOT, arguments, required, session_and_outputs


def main() -> None:
    args = arguments(__doc__)
    session, out = session_and_outputs(args)
    required(out, "WebsiteBucketName", "CloudFrontDistributionId", "WebsiteUrl", "ApiUrl")
    frontend = ROOT / "frontend"
    config_text = (frontend / "config.js").read_text(encoding="utf-8")
    # Parse the generated config, never execute arbitrary JavaScript.
    try:
        config = json.loads(config_text.split("=", 1)[1].strip().removesuffix(";"))
    except (ValueError, IndexError) as exc:
        raise SystemExit("Run scripts/aws_configure.py first; config.js is not a generated deployment config") from exc
    if config.get("AUTH_MODE") != "cognito" or config.get("API_BASE", "").rstrip("/") != out["ApiUrl"].rstrip("/"):
        raise SystemExit("Frontend config does not match this AWS stack. Run scripts/aws_configure.py first.")
    s3 = session.client("s3")
    count = 0
    for path in sorted(frontend.rglob("*")):
        if not path.is_file() or path.name.startswith(".") or path.name.endswith((".map", ".tmp", ".example.js")):
            continue
        key = path.relative_to(frontend).as_posix()
        mime = {".js": "application/javascript", ".svg": "image/svg+xml"}.get(path.suffix)
        mime = mime or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        cache = "no-cache, no-store, must-revalidate" if key in ("index.html", "config.js") else "public, max-age=300"
        s3.put_object(Bucket=out["WebsiteBucketName"], Key=key, Body=path.read_bytes(), ContentType=mime,
                      CacheControl=cache, ServerSideEncryption="AES256")
        count += 1
    result = session.client("cloudfront").create_invalidation(
        DistributionId=out["CloudFrontDistributionId"],
        InvalidationBatch={"CallerReference": "kal-subah-" + uuid.uuid4().hex,
                           "Paths": {"Quantity": 1, "Items": ["/*"]}})
    print(f"Uploaded {count} frontend files to the private origin.")
    print("CloudFront invalidation:", result["Invalidation"]["Id"])
    print("Open after the invalidation completes:", out["WebsiteUrl"])


if __name__ == "__main__":
    main()
