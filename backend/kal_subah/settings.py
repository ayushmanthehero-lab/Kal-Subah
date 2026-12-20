"""Explicit runtime configuration. Local privileges cannot activate inside Lambda."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    vercel: bool = field(default_factory=lambda: bool(os.getenv("VERCEL")))
    aws: bool = field(default_factory=lambda: (bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME")) and not bool(os.getenv("VERCEL"))) or os.getenv("APP_ENV") == "aws")
    store_backend: str = field(default_factory=lambda: os.getenv("STORE_BACKEND", "sqlite"))
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR") or ("/tmp/kal-subah-data" if os.getenv("VERCEL") else "./.data")).resolve())
    table_name: str = field(default_factory=lambda: os.getenv("TABLE_NAME", ""))
    evidence_bucket: str = field(default_factory=lambda: os.getenv("EVIDENCE_BUCKET", ""))
    job_queue_url: str = field(default_factory=lambda: os.getenv("JOB_QUEUE_URL", ""))
    auto_draft: bool = field(default_factory=lambda: os.getenv("AUTO_DRAFT_NOTICES", "false").lower() == "true")
    bedrock_model_id: str = field(default_factory=lambda: os.getenv("BEDROCK_MODEL_ID", ""))
    region: str = field(default_factory=lambda: os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "ap-south-1")))
    bedrock_region: str = field(default_factory=lambda: os.getenv("BEDROCK_REGION", ""))
    cognito_user_pool_id: str = field(default_factory=lambda: os.getenv("COGNITO_USER_POOL_ID", ""))
    cognito_client_id: str = field(default_factory=lambda: os.getenv("COGNITO_CLIENT_ID", ""))
    cognito_domain: str = field(default_factory=lambda: os.getenv("COGNITO_DOMAIN", ""))
    email_from: str = field(default_factory=lambda: os.getenv("EMAIL_FROM", ""))
    local_monitor: bool = field(default_factory=lambda: os.getenv("KAL_SUBAH_LOCAL_MONITOR") == "1")
    schedules_enabled: bool = field(default_factory=lambda: os.getenv("SOURCE_SCHEDULES_ENABLED", "false").lower() == "true")
    local_admin_token: str = field(default_factory=lambda: os.getenv("LOCAL_ADMIN_TOKEN") or secrets.token_urlsafe(32))
    max_download_bytes: int = 5 * 1024 * 1024
    max_pdf_pages: int = 25
    max_document_chars: int = 140_000
    max_fetch_seconds: int = 20
    # A full check must fit inside the queue worker's five-minute budget.
    max_links_per_check: int = 10

    @property
    def auth_mode(self) -> str:
        if self.aws:
            return "cognito"
        if self.vercel:
            return "cognito" if (self.cognito_user_pool_id and self.cognito_client_id) else "public"
        return "local"

    @property
    def cors_origins(self) -> list[str]:
        configured = os.getenv("CORS_ORIGINS", "")
        if configured:
            return [x.strip().rstrip("/") for x in configured.split(",") if x.strip() and x.strip() != "*"]
        return [] if (self.aws or self.vercel) else ["http://localhost:8000", "http://127.0.0.1:8000"]

    def validate(self) -> None:
        if self.aws:
            if self.store_backend != "dynamodb" or not self.table_name:
                raise RuntimeError("AWS runtime requires DynamoDB and TABLE_NAME")
            if not self.cognito_user_pool_id or not self.cognito_client_id:
                raise RuntimeError("AWS runtime requires a Cognito user pool and application client")
            if not self.evidence_bucket:
                raise RuntimeError("AWS runtime requires EVIDENCE_BUCKET")
        else:
            self.data_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
