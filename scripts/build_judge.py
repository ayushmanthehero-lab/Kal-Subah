"""Create an isolated Vercel build without school databases or credentials."""
from pathlib import Path
import shutil
import sys
ROOT=Path(__file__).resolve().parents[1]
dest=Path(sys.argv[1])
dest.mkdir(exist_ok=False)
for folder in ["frontend","backend/kal_subah"]:
    for f in (ROOT/folder).rglob("*"):
        if not f.is_file() or f.is_symlink() or f.suffix not in {".py",".html",".js",".json",".css",".woff2",".svg",".png",".webmanifest"}:
            continue
        if f.name in ("aws_jobs.py","reviewer.js","school.js","guided-review.js","sources.js","config.js") or ".example." in f.name:
            continue
        out=dest/f.relative_to(ROOT)
        out.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(f,out)
(dest/"frontend/config.js").write_text("window.KAL_SUBAH_CONFIG=Object.freeze({});")
shutil.copyfile(ROOT/"judge.py",dest/"app.py")
(dest/"vercel.json").write_text('{"regions":["bom1"],"functions":{"app.py":{"maxDuration":60,"includeFiles":"{frontend/**,backend/**}"}}}')
(dest/"requirements.txt").write_text("fastapi>=0.115,<1\npydantic>=2.10,<3\nboto3>=1.35,<2\nPyJWT[crypto]>=2.10,<3\ncryptography>=44\ncedarpy>=4.8,<5\npypdf>=6.21.4,<7\ntzdata\nuvicorn>=0.34\n")
