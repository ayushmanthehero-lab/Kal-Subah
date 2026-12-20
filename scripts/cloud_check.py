"""Verify the deployed API. One billable model call. No credentials or personal data sent by the client."""
import argparse
import json
import urllib.request
from urllib.parse import urlsplit


def verify(base, origin=None, local=False):
    base = base.rstrip("/")
    url = urlsplit(base)
    if not url.hostname or url.username or url.password or url.query or url.fragment or (
        url.scheme != "https" and not (local and url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost"))
    ):
        raise ValueError("Use an HTTPS API base, or --local with the loopback server.")

    def request(path, data=None, preflight=False):
        headers = {"Origin": origin} if origin else {}
        if preflight:
            headers.update({"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
        elif data:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(base + path, data=json.dumps(data).encode() if data else None,
                                     headers=headers, method="OPTIONS" if preflight else None)
        with urllib.request.urlopen(req, timeout=65) as response:
            if origin and response.headers.get("access-control-allow-origin") != origin:
                raise RuntimeError("Vercel origin missing in CORS response")
            if preflight:
                if ("POST" not in response.headers.get("access-control-allow-methods", "") or
                        "content-type" not in response.headers.get("access-control-allow-headers", "").lower()):
                    raise RuntimeError("Preflight did not authorize JSON POST")
                return
            return json.load(response)

    if request("/api/health").get("status") != "ok":
        raise RuntimeError("API health failed")
    config = request("/api/config")
    if not local and (config.get("auth_mode") != "cognito" or config.get("region") != "ap-south-1"):
        raise RuntimeError("Expected Mumbai Cognito configuration")
    if not request("/api/schools").get("schools"):
        raise RuntimeError("No registered schools returned")
    if origin:
        request("/api/ask", preflight=True)
    print("Health, configuration and school read passed.")
    if not config["features"].get("bedrock"):
        raise RuntimeError("Bedrock is disabled. Configure it and restart the app.")
    answer = request("/api/ask", {"question": "Compare both children", "mode": "replay",
                                  "scenario_id": "delhi-primary-online"})
    if answer.get("engine") != "amazon_bedrock" or answer.get("ai_fallback"):
        raise RuntimeError("Local fallback detected. Check region, token expiry, IAM, model access and logs.")
    if answer.get("mode") != "replay" or [d["attendance"] for d in answer["decisions"]] != ["remote", "physical"]:
        raise RuntimeError("Unexpected replay result")
    print("Validated Bedrock response. Class 3 remote, Class 9 physical. Historical only.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("--origin")
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    verify(args.base, args.origin, args.local)
