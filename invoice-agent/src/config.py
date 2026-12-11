"""Agent configuration, read from the environment.

Azure OpenAI settings are read by chain.model: AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY,
AZURE_OPENAI_DEPLOYMENT (or AZURE_OPENAI_DEPLOYMENT_NAME) and optional AZURE_OPENAI_API_VERSION.
Each user brings their own Azure key. With no key the agent runs in replay mode: recorded
Azure responses for the sample invoices stand in for the model, and everything else is real.

Folder paths default to the repository layout, resolved from the chain package, so they do
not depend on the folder the process starts in.
"""
from pathlib import Path

from chain.run import DEFAULT_OUT_DIR, DEFAULT_PDF_DIR, DEFAULT_REPLAY_DIR, DEFAULT_TEMPLATE


class Config:
    def __init__(self, env):
        self.PORT = int(env.get("PORT", 3978))
        self.HOST = env.get("HOST", "localhost")
        self.inbox = Path(env.get("INVOICE_INBOX") or DEFAULT_PDF_DIR)
        self.template = Path(env.get("INVOICE_TEMPLATE") or DEFAULT_TEMPLATE)
        self.output = Path(env.get("INVOICE_OUTPUT") or DEFAULT_OUT_DIR)
        self.replay_dir = DEFAULT_REPLAY_DIR
        # Required for a Teams deployment: the client's tenant ID, and the Entra object IDs of
        # the finance users. Comma-separated. Empty means no restriction (local use only).
        self.allowed_tenants = {t.strip() for t in env.get("ALLOWED_TENANT_IDS", "").split(",") if t.strip()}
        self.allowed_users = {u.strip() for u in env.get("ALLOWED_USER_IDS", "").split(",") if u.strip()}
        # With no bot credentials the agent only works with a local client (the Playground).
        # Once it has a client ID it can be reached from Teams, and then both lists are required.
        self.registered = bool(env.get("CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID"))
        has_key = all(env.get(n) for n in ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY"))
        has_deployment = bool(env.get("AZURE_OPENAI_DEPLOYMENT") or env.get("AZURE_OPENAI_DEPLOYMENT_NAME"))
        self.live = has_key and has_deployment

    @property
    def mode_note(self) -> str:
        if self.live:
            return "Mode: **live** (your Azure OpenAI deployment reads each invoice)."
        return ("Mode: **replay**. No Azure key is set, so recorded Azure responses for the 12 sample "
                "invoices stand in for the model. Grounding, checks and the workbook are real. "
                "Add your own key to `.env` for live runs.")
