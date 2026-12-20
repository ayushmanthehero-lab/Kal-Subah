"""Build a frontend-only Vercel directory pointing at the AWS API."""
import json
import shutil
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

url = sys.argv[1].rstrip("/")
u = urlsplit(url)
if u.scheme != "https" or not u.hostname or u.username or u.password or u.query or u.fragment:
    raise SystemExit("Use an HTTPS API base URL without credentials, query or fragment")
out = Path(sys.argv[2])
source = Path(__file__).resolve().parents[1] / "frontend"
if not re.fullmatch(r"[A-Za-z0-9.-]+", u.hostname) or u.path or u.port:
    raise SystemExit("Use the SAM ApiUrl HTTPS origin without a path or port")
if out.exists():
    raise SystemExit("Output already exists. Choose a fresh directory to avoid stale files.")
out.mkdir(parents=True)
for src in source.rglob("*"):
    if (not src.is_file() or src.is_symlink() or src.suffix not in {".js",".html",".css",".svg",".png",".woff2",".webmanifest"}
            or src.name.startswith("config.") or ".example." in src.name
            or any(x.startswith(".") for x in src.relative_to(source).parts)):
        continue
    target = out / src.relative_to(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, target)
(out / "config.js").write_text("window.KAL_SUBAH_CONFIG=Object.freeze(" +
                               json.dumps({"API_BASE": url}) + ");")
headers = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
           "Referrer-Policy": "no-referrer", "Cache-Control": "no-cache",
           "Content-Security-Policy": "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; img-src 'self' data:; connect-src 'self' " + url + " https://*.auth.ap-south-1.amazoncognito.com"}
(out / "vercel.json").write_text(json.dumps({"framework": None, "headers": [{"source": "/(.*)",
    "headers": [{"key": key, "value": val} for key, val in headers.items()]}]}, indent=2))
