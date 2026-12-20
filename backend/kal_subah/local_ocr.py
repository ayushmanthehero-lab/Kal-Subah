"""Local-only OCR for public PDF copies in the isolated preview."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from .long_documents import attach_text
from .repository import ConflictError

PROVENANCE="windows_ocr_requires_review"


def recognize(path, timeout):
    if os.name!="nt":
        return None, "Windows OCR unavailable"
    # Pass the file as data. No filenames or PDF contents become PowerShell code.
    env={key:os.environ[key] for key in ("SystemRoot","WINDIR","TEMP","TMP","USERPROFILE","LOCALAPPDATA",
        "APPDATA","ProgramFiles","ProgramData","SystemDrive","ComSpec") if key in os.environ}
    system=Path(os.environ["SystemRoot"])/"System32"
    exe=system/"WindowsPowerShell/v1.0/powershell.exe"
    env.update(KS_SCAN_PDF=str(path.resolve()),KS_IMAGE="1" if path.suffix.lower() in (".jpg",".jpeg",".png") else "0",PATH=str(system))
    command=Path(__file__).with_name("read_scan.ps1").read_text(encoding="ascii")
    run=subprocess.run([str(exe),"-NoProfile","-NonInteractive","-Command",command],
        stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
        env=env,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
    if run.returncode==12:
        return None,"English OCR unavailable"
    if run.returncode:
        return None,"Windows could not read PDF"
    return json.loads(run.stdout.decode("utf-8-sig")),None


def recover(service,doc):
    cfg=service.config
    digest=doc.get("sha256","")
    key=doc.get("source_id")
    count=doc.get("page_count")
    if (cfg.aws or cfg.auth_mode!="local" or cfg.store_backend!="sqlite" or cfg.auto_draft
            or key not in {"mams-circulars","delhi-doe"} or doc.get("origin")!="official_website"
            or doc.get("content_type")!="application/pdf" or doc.get("replaced_by")
            or doc.get("status")!="needs_ocr" or doc.get("text") or not re.fullmatch("[a-f0-9]{64}",digest)
            or type(count)!=int or not 1<=count<=min(25,cfg.max_pdf_pages)):
        return doc,"Not eligible for local OCR"
    root=cfg.data_dir.resolve()
    path=(root/"evidence"/key/(digest+".pdf")).resolve()
    try:
        if (root not in path.parents or not path.is_file() or path.stat().st_size>cfg.max_download_bytes
                or hashlib.sha256(path.read_bytes()).hexdigest()!=digest):
            return doc,"Original unavailable or changed"
        pages,error=recognize(path,min(120,25+12*count))
        if error:
            return doc,error
        if (not isinstance(pages,list) or len(pages)!=count or
                any(not isinstance(t,str) or len(re.findall(r"[^\W_]",t))<30 for t in pages)):
            return doc,"Too little readable text"
        text="\n\n".join(f"[Page {i}]\n{t.strip()}" for i,t in enumerate(pages,1))
        if len(text)>cfg.max_document_chars:
            return doc,"Text exceeds size limit"
        updated=dict(doc,status="pending",text_provenance=PROVENANCE,candidate=None,error=None)
        attach_text(service.store,updated,text)
        service.store.atomic([("DOCUMENT",doc["id"],updated,doc["version"]),
            service.audit("evidence.ocr","local:windows",{"document_id":doc["id"],"pages":count})])
        return service.store.get("DOCUMENT",doc["id"]),None
    except subprocess.TimeoutExpired:
        return doc,"OCR timed out"
    except (OSError,ValueError,ConflictError,subprocess.SubprocessError):
        return doc,"Local OCR unavailable or file changed"
