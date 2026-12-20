"""Isolated parent session. Bedrock requires explicit --ergo. Public scanning and billable review are independent options."""
import os
import sqlite3
import shutil
import sys
import tempfile
import threading
import webbrowser
from contextlib import closing
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))


def main():
    import uvicorn
    import argparse
    from run_local import _pick_port
    cli=argparse.ArgumentParser()
    cli.add_argument("--port",type=int,default=8766)
    cli.add_argument("--no-browser",action="store_true")
    cli.add_argument("--ergo",action="store_true",help="Use configured Bedrock for parent questions only")
    cli.add_argument("--schools",action="store_true",help="Monitor supported public campuses")
    cli.add_argument("--collect",action="store_true",help="Refresh registered public sources hourly in this session")
    cli.add_argument("--review-ergo",action="store_true",help="Up to eight billed AI document checks in this session")
    args=cli.parse_args()
    if args.review_ergo and not (args.ergo and args.collect):
        cli.error("Document review needs --ergo and --collect")
    if args.ergo:
        env_path=root/".env"
        if not env_path.is_file():
            env_path=Path(r"G:\amazon hackathon\kal-subah\.env")
        if env_path.is_file():
            for raw in env_path.read_text(encoding="utf-8-sig").splitlines():
                name,_,value=raw.partition("=")
                if name.strip() in {"BEDROCK_MODEL_ID","BEDROCK_REGION","AWS_BEARER_TOKEN_BEDROCK","AWS_PROFILE"}:
                    os.environ.setdefault(name.strip(),value.strip().strip(chr(34)+chr(39)))
        if "ergo" not in os.getenv("BEDROCK_MODEL_ID","global.amazon.ergo-1.0").lower():
            raise SystemExit("Set BEDROCK_MODEL_ID to your authorized Ergo profile in .env.")
        if not (os.getenv("BEDROCK_MODEL_ID") or os.getenv("AWS_BEARER_TOKEN_BEDROCK")):
            raise SystemExit("No Bedrock settings available. See PARENT_ASSISTANT.md.")
        os.environ.setdefault("BEDROCK_REGION","ap-south-1")
        os.environ["PARENT_LOCAL_FAMILY"]="1"
        print("Ergo enabled. Each question can trigger two billable calls. Setup stays local.")
    else:
        os.environ.update(BEDROCK_MODEL_ID="", AWS_BEARER_TOKEN_BEDROCK="")
    try:
        port=_pick_port(args.port)
    except SystemExit:
        port=_pick_port(None)
        print("The usual port is busy. Saved profiles stay on the earlier port.")
    url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as scratch:
        os.environ.update(DATA_DIR=scratch, APP_ENV="local", STORE_BACKEND="sqlite",
                          JOB_QUEUE_URL="", AUTO_DRAFT_NOTICES="false",
                          AUTO_MAMS_LEAVE="false", EMAIL_FROM="", KAL_SUBAH_LOCAL_MONITOR="0",
                          CORS_ORIGINS=url, VERCEL="", AWS_LAMBDA_FUNCTION_NAME="")
        for folder in [root, Path(r"G:\amazon hackathon\parent\kal-subah")]:
            db = folder / ".data" / "kal_subah.sqlite3"
            if db.is_file():
                # Read-only volumes may forbid SQLite from locking the WAL index.
                # Stage only a stable file pair and rebuild the index in temporary storage.
                files = [db, Path(str(db)+"-wal")]
                def stamps():
                    return [(x.stat().st_size,x.stat().st_mtime_ns) if x.exists() else None for x in files]
                before = stamps()
                for i, path in enumerate(files):
                    if before[i]:
                        shutil.copyfile(path,Path(scratch)/("stage.sqlite3-wal" if i else "stage.sqlite3"))
                if before != stamps():
                    raise RuntimeError("Database changed during preview. Retry when the source check finishes.")
                with closing(sqlite3.connect(Path(scratch)/"stage.sqlite3")) as src, closing(
                        sqlite3.connect(Path(scratch)/db.name)) as dst:
                    src.backup(dst)
                    if dst.execute("pragma quick_check").fetchone()[0] != "ok":
                        raise RuntimeError("Snapshot verification failed")
                print("Using an isolated copy of", db)
                break
        else:
            print("No existing database found. Preview uses the initial school registry.")
        feed=None
        if args.collect:
            from kal_subah.preview_feed import PreviewFeed
            from kal_subah.service import get_service
            service=get_service()
            if Path(service.config.data_dir).resolve()!=Path(scratch).resolve():
                raise RuntimeError("Preview database not isolated")
            feed=service.preview_feed=PreviewFeed(service,use_ergo=args.review_ergo)
            if args.schools:
                from kal_subah.campus_network import CampusNetwork
                service.network=CampusNetwork(service,feed)
                feed.mams_enabled.clear()
            threading.Thread(target=feed.run,daemon=True,name="public-feed").start()
            print("Checking selected schools and Delhi hourly while open.", "Up to 8 billable document calls." if args.review_ergo else "No automatic AI charges.",url)
        else:
            print("Isolated parent session. No background monitoring. Open",url)
        if "--no-browser" not in sys.argv:
            threading.Timer(3, lambda: webbrowser.open(url)).start()
        try:
            uvicorn.run("kal_subah.api:app",host="127.0.0.1",port=port)
        finally:
            if feed:
                feed.stop.set()


if __name__ == "__main__":
    main()
