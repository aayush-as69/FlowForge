"""Runtime configuration. Secrets must be injected in production."""
import os
import re
import secrets
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent


def _load_dotenv() -> None:
    env_file = ROOT_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, _, value = line.partition("=")
        value = value.strip()
        if value[:1] in ("'", '"') and value.count(value[0]) >= 2:
            value = value[1:value.index(value[0], 1)]  # quoted: everything after the closing quote is a comment
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
        os.environ.setdefault(key.strip(), value)


def _normalize_db_url(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def _env_enabled(name: str) -> bool:
    return os.getenv(name, "").strip() == "1"


def _secret_key() -> str:
    env = os.getenv("SECRET_KEY")
    if env:
        if len(env) < 32:
            raise RuntimeError("SECRET_KEY must contain at least 32 characters.")
        return env
    if os.getenv("APP_ENV", "development").lower() in {"production", "prod"}:
        raise RuntimeError("SECRET_KEY is required when APP_ENV=production.")
    key_file = BACKEND_DIR / ".secret_key"
    if key_file.exists():
        key = key_file.read_text().strip()
        if len(key) >= 32:
            return key
    key = secrets.token_urlsafe(48)
    try:
        key_file.write_text(key)
        key_file.chmod(0o600)
    except OSError:
        pass
    return key


class Settings:
    def __init__(self) -> None:
        _load_dotenv()
        self.app_env = (os.getenv("APP_ENV", "development").strip() or "development").lower()
        self.database_url = _normalize_db_url(os.getenv("DATABASE_URL", "sqlite:///./flowforge.db"))
        self.secret_key = _secret_key()
        self.session_hours = int(os.getenv("SESSION_HOURS", "12"))
        self.cookie_secure = os.getenv("COOKIE_SECURE", "1" if self.app_env in {"production", "prod"} else "0") == "1"
        if self.app_env in {"production", "prod"} and not self.cookie_secure:
            raise RuntimeError("COOKIE_SECURE=1 is required in production.")
        self.bcrypt_rounds = int(os.getenv("BCRYPT_ROUNDS", "12"))
        self.step_delay = float(os.getenv("FF_STEP_DELAY", "0.9"))
        # How many trusted proxies append the client address to X-Forwarded-For (a platform load balancer such as
        # Render = 1). 0 (default) ignores the header, because Next.js passes a client-supplied value through unchanged.
        # Used only to tell clients apart for the per-IP login throttle.
        self.trusted_proxy_hops = max(0, int(os.getenv("TRUSTED_PROXY_HOPS", "0")))
        # Per-user request budget per minute for signed-in traffic, per process. 0 disables.
        self.rate_limit_per_min = int(os.getenv("RATE_LIMIT_PER_MIN", "600"))
        self.rate_limit_writes_per_min = int(os.getenv("RATE_LIMIT_WRITES_PER_MIN", "120"))
        # Real email: leave SMTP_HOST empty to keep the simulated adapter.
        self.smtp_host = os.getenv("SMTP_HOST", "").strip()
        self.smtp_port = int(os.getenv("SMTP_PORT", "587"))
        self.smtp_user = os.getenv("SMTP_USER", "")
        self.smtp_password = os.getenv("SMTP_PASSWORD", "")
        self.smtp_from = os.getenv("SMTP_FROM", "")
        self.smtp_starttls = os.getenv("SMTP_STARTTLS", "1") == "1"
        self.smtp_timeout = float(os.getenv("SMTP_TIMEOUT", "10"))
        self.smtp_redirect_to = os.getenv("SMTP_REDIRECT_TO", "").strip()  # sandbox: deliver everything to one inbox
        # HTTPS email API (Resend). Used instead of SMTP when set; hosts such as Render's free tier block SMTP ports.
        self.resend_api_key = os.getenv("RESEND_API_KEY", "").strip()
        self.resend_from = os.getenv("RESEND_FROM", "").strip()  # a sender on a domain verified in Resend
        self.resend_timeout = float(os.getenv("RESEND_TIMEOUT", "15"))
        self.resend_base_url = os.getenv("RESEND_BASE_URL", "https://api.resend.com").rstrip("/")
        # Sign-in extras. The public demo login is OFF unless explicitly enabled: it signs anyone with the URL in as a manager.
        self.demo_public_login = os.getenv("DEMO_PUBLIC_LOGIN", "0").strip() == "1"
        self.demo_public_email = os.getenv("DEMO_PUBLIC_EMAIL", "demo@flowforge.demo").strip().lower()
        self.demo_session_hours = float((os.getenv("DEMO_SESSION_HOURS") or "").strip() or "1")
        # A blank value is intentionally equivalent to off. This feature grants public access to every demo role.
        self.demo_role_switch = _env_enabled("DEMO_ROLE_SWITCH")
        # Base URL used in password reset links (Render provides RENDER_EXTERNAL_URL). Never taken from request headers.
        self.app_url = (os.getenv("APP_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
        self.password_reset_minutes = int(os.getenv("PASSWORD_RESET_MINUTES", "30"))
        self.forgot_ip_limit = int(os.getenv("FORGOT_IP_LIMIT", "10"))  # reset requests per client IP per hour
        self.forgot_global_limit = int(os.getenv("FORGOT_GLOBAL_LIMIT", "200"))  # and across all clients, to cap outbound mail
        # Olostep live web research (market price benchmarks, vendor signals). Leave the key empty to stay simulated.
        self.olostep_api_key = os.getenv("OLOSTEP_API_KEY", "").strip()
        self.olostep_base_url = os.getenv("OLOSTEP_BASE_URL", "https://api.olostep.com").strip().rstrip("/")
        self.olostep_timeout = float(os.getenv("OLOSTEP_TIMEOUT", "45"))
        self.crustdata_api_key = os.getenv("CRUSTDATA_API_KEY", "").strip()
        self.crustdata_base_url = os.getenv("CRUSTDATA_BASE_URL", "https://api.crustdata.com").strip().rstrip("/")
        self.crustdata_timeout = float(os.getenv("CRUSTDATA_TIMEOUT", "60"))
        self.crustdata_max_credits_per_call = float(os.getenv("CRUSTDATA_MAX_CREDITS_PER_CALL", "10"))  # ceiling for one tool call
        self.crustdata_daily_credits = float(os.getenv("CRUSTDATA_DAILY_CREDITS", "100"))  # per organisation, rolling 24 hours
        # A vendor unit price this far above/below the researched typical market price is flagged (never auto-blocked).
        self.market_tolerance_pct = float(os.getenv("MARKET_TOLERANCE_PCT", "25"))
        self.retry_backoff = float(os.getenv("FF_RETRY_BACKOFF", "0.8"))
        self.sync_runner = os.getenv("FF_SYNC_RUNNER", "0") == "1"
        # Assumptions behind the savings estimate (shown next to every figure in the UI; override per deployment).
        self.roi = {
            "currency": os.getenv("ROI_CURRENCY", "INR"),
            "manual_minutes_per_request": float(os.getenv("ROI_MANUAL_MINUTES", "45")),
            "hourly_cost": float(os.getenv("ROI_HOURLY_COST", "600")),
            "human_review_minutes": float(os.getenv("ROI_HUMAN_REVIEW_MINUTES", "8")),
            "llm_call_cost": float(os.getenv("ROI_LLM_CALL_COST", "1.5")),
            "tool_call_cost": float(os.getenv("ROI_TOOL_CALL_COST", "0.2")),
        }
        self.seed_demo = os.getenv("FF_SEED", "0") == "1"
        # Scripted demo scenarios (with injected faults) are on in development and off in production unless asked for.
        self.demo_mode = os.getenv("FF_DEMO_MODE", "0" if self.app_env in {"production", "prod"} else "1") == "1"
        if self.app_env in {"production", "prod"} and self.seed_demo:
            raise RuntimeError("FF_SEED=1 is forbidden in production; provision an administrator with create_admin.py.")
        self.demo_password = os.getenv("DEMO_PASSWORD")
        if self.seed_demo and not self.demo_password:
            raise RuntimeError("DEMO_PASSWORD must be set explicitly when FF_SEED=1.")
        self.llm_api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
        self.llm_base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
        self.llm_model = os.getenv("LLM_MODEL", "gpt-4o-mini")
        self.llm_timeout = float(os.getenv("LLM_TIMEOUT", "12"))
        # Agent harness limits (see docs/RELIABILITY.md). Every one has a safe default and can be tuned per deployment.
        self.llm_disabled = _env_enabled("LLM_DISABLED")  # kill switch: fall back to the deterministic logic everywhere
        self.llm_max_retries = int(os.getenv("LLM_MAX_RETRIES", "2"))  # transient errors (429, 5xx, timeouts)
        self.llm_validation_retries = int(os.getenv("LLM_VALIDATION_RETRIES", "2"))  # schema errors fed back to the model
        self.llm_max_output_tokens = int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "800"))
        self.llm_max_calls_per_trace = int(os.getenv("LLM_MAX_CALLS_PER_TRACE", "12"))
        self.llm_max_tokens_per_trace = int(os.getenv("LLM_MAX_TOKENS_PER_TRACE", "40000"))
        self.llm_prompt_chars = int(os.getenv("LLM_PROMPT_CHARS", "4000"))  # cap on outside text in one prompt
        self.workflow_deadline_s = float(os.getenv("FF_WORKFLOW_DEADLINE_S", "600"))  # wall clock for one engine run
        self.tool_max_identical_calls = int(os.getenv("FF_TOOL_MAX_IDENTICAL_CALLS", "3"))
        self.tool_retry_attempts = int(os.getenv("FF_TOOL_RETRY_ATTEMPTS", "3"))
        self.tool_audit_output_chars = int(os.getenv("FF_TOOL_AUDIT_OUTPUT_CHARS", "4000"))
        self.disabled_tools = frozenset(t.strip() for t in os.getenv("FF_DISABLED_TOOLS", "").split(",") if t.strip())
        self.port = int(os.getenv("FLOWFORGE_API_PORT", "8000"))
        self.api_metric_retention_days = max(7, int(os.getenv("API_METRIC_RETENTION_DAYS", "90")))


settings = Settings()
