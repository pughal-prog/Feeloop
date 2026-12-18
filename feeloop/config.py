"""Settings: policy file plus environment variables."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


_load_dotenv(ROOT / ".env")


@dataclass
class Policy:
    institution: str = "Demo College"
    duplicate_resolution: str = "adjust_if_future_due_else_refund"
    auto_refund_limit_inr: float = 50000
    max_refund_total_per_run_inr: float = 1500000
    min_identification_confidence: float = 0.85
    min_identification_margin: float = 0.08
    amount_tolerance_inr: float = 1
    late_auth: str = "capture_if_unpaid_else_let_auto_refund"
    refundable_sources: list = field(default_factory=lambda: ["razorpay"])
    max_execution_errors_before_halt: int = 5
    debit_confirmation_sla_days: int = 5

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Policy":
        path = Path(path or os.getenv("FEELOOP_POLICY", ROOT / "policy.json"))
        data = json.loads(path.read_text())
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class Settings:
    data_dir: Path = Path(os.getenv("FEELOOP_DATA_DIR", ROOT / "data"))
    db_path: Path = Path(os.getenv("FEELOOP_DB", ROOT / "runs" / "feeloop.db"))
    gateway: str = os.getenv("FEELOOP_GATEWAY", "mock")  # mock | razorpay
    razorpay_key_id: str = os.getenv("RAZORPAY_KEY_ID", "")
    razorpay_key_secret: str = os.getenv("RAZORPAY_KEY_SECRET", "")
    razorpay_webhook_secret: str = os.getenv("RAZORPAY_WEBHOOK_SECRET", "feeloop-demo-secret")
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    llm_model: str = os.getenv("FEELOOP_LLM_MODEL", "claude-haiku-5-5")
    dry_run: bool = os.getenv("FEELOOP_DRY_RUN", "false").lower() == "true"
