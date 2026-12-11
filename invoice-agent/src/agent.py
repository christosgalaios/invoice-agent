"""Invoice Agent: a Microsoft 365 custom engine agent around the invoice chain.

Commands (typed in Teams or the Agents Playground):
  run    read every PDF in the invoice folder, fill a copy of the finance template,
         and reply with what was read and which invoices need a person
  last   repeat the summary of the last run
  help   list the commands

The agent never chats about invoices with a model. The only model call is the
chain's extraction step (Azure OpenAI), which copies fields and never decides.

Custom engine agents cannot take file attachments in Teams, so the invoices come
from a folder (INVOICE_INBOX). In production that folder would be a SharePoint or
OneDrive library read through Microsoft Graph.
"""
import asyncio
import os
import sys
import traceback
from pathlib import Path

from dotenv import load_dotenv

from microsoft_agents.hosting.core import (
    AgentApplication,
    TurnState,
    TurnContext,
    MemoryStorage,
)
from microsoft_agents.activity import (
    load_configuration_from_env,
    ActivityTypes,
)
from microsoft_agents.hosting.aiohttp import CloudAdapter
from microsoft_agents.authentication.msal import MsalConnectionManager

from config import Config
from chain.run import REPO_ROOT, run_batch

load_dotenv()

config = Config(os.environ)
agents_sdk_config = load_configuration_from_env(os.environ)

storage = MemoryStorage()
connection_manager = MsalConnectionManager(**agents_sdk_config)
adapter = CloudAdapter(connection_manager=connection_manager)

agent_app = AgentApplication[TurnState](
    storage=storage,
    adapter=adapter,
    connection_manager=connection_manager,
    **agents_sdk_config
)

HELP = (
    "I read promotion invoices and fill in the finance sheet.\n\n"
    "- **run**: read every PDF in the invoice folder and fill a new copy of the sheet\n"
    "- **last**: show the summary of the last run again\n"
    "- **help**: show this list\n\n"
    "Invoice folder: `{inbox}`\n\n"
    "{mode}"
)

_running = False  # set before the background task starts, so a second "run" cannot slip in
_last_summary: dict[str, str] = {}  # per conversation, so one chat never sees another's results


def _allowed(context: TurnContext) -> bool:
    """In Teams, only the client's tenant and the named users may use the agent. Fails closed:
    a registered bot with either list empty answers nobody. Locally, with no bot credentials,
    the lists may be empty; the Docker ports are bound to 127.0.0.1."""
    if config.registered and not (config.allowed_tenants and config.allowed_users):
        return False
    activity = context.activity
    tenant = getattr(activity.conversation, "tenant_id", None)
    user = getattr(activity.from_property, "aad_object_id", None)
    if config.allowed_tenants and tenant not in config.allowed_tenants:
        return False
    if config.allowed_users and user not in config.allowed_users:
        return False
    return True


def _shown(path: Path) -> str:
    """Show output paths relative to the repository, so they match the host folder under Docker too."""
    try:
        return Path(path).resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(path)


def format_summary(summary: dict) -> str:
    flagged = summary["flagged"]
    lines = [
        "Replay run: recorded Azure responses, no key used." if summary["mode"] == "replay" else "Live run on Azure OpenAI.",
        f"Read **{summary['invoices']}** invoices, **{summary['lines']}** product lines.",
        f"**{len(flagged)}** need a person before anything is paid.",
        "",
    ]
    for item in flagged:
        lines.append(f"- **{item['file']}**: " + "; ".join(item["reasons"]))
    lines += [
        "",
        f"Every amount was read back from the workbook and matched to the penny ({summary['money_cells_verified']} cells).",
        f"Workbook: `{_shown(summary['workbook'])}`",
        f"Audit record: `{_shown(summary['record'])}`",
    ]
    return "\n".join(lines)


@agent_app.conversation_update("membersAdded")
async def on_members_added(context: TurnContext, _state: TurnState):
    await context.send_activity(HELP.format(inbox=config.inbox, mode=config.mode_note))


_background: set[asyncio.Task] = set()


async def _run_and_report(context: TurnContext) -> None:
    """Run the batch off the request, then post the result back into the conversation.
    The channel gets its answer at once; a batch takes about a minute."""
    global _running
    reference = context.activity.get_conversation_reference()
    try:
        summary = await asyncio.to_thread(
            run_batch, config.inbox, config.template, config.output, lambda _msg: None,
            None if config.live else config.replay_dir,
        )
        message = format_summary(summary)
        _last_summary[context.activity.conversation.id] = message
    except Exception as exc:  # e.g. the template headers changed (B7) or a read-back mismatch
        traceback.print_exc()
        message = f"The run stopped. Check the output folder before using any workbook: {type(exc).__name__}: {exc}"
    finally:
        _running = False

    async def send(turn: TurnContext):
        await turn.send_activity(message)

    await context.adapter.continue_conversation_with_claims(
        context.identity, reference.get_continuation_activity(), send
    )


@agent_app.activity(ActivityTypes.message)
async def on_message(context: TurnContext, _state: TurnState):
    global _running
    command = (context.activity.text or "").strip().lower()
    if not _allowed(context):
        await context.send_activity("You are not on the list of people who can use this agent. "
                                    "An administrator sets ALLOWED_TENANT_IDS and ALLOWED_USER_IDS.")
        return

    if command == "run":
        if _running:
            await context.send_activity("A run is already going. I will not start a second one.")
            return
        pdfs = sorted(config.inbox.glob("*.pdf"))
        if not pdfs:
            await context.send_activity(f"No PDFs in `{config.inbox}`.")
            return
        _running = True
        wait = "about a minute" if config.live else "a few seconds"
        await context.send_activity(f"Reading {len(pdfs)} invoices. This takes {wait}.")
        task = asyncio.create_task(_run_and_report(context))
        _background.add(task)
        task.add_done_callback(_background.discard)
        return

    if command == "last":
        await context.send_activity(
            _last_summary.get(context.activity.conversation.id) or "No run yet in this conversation. Type **run**."
        )
        return

    await context.send_activity(HELP.format(inbox=config.inbox, mode=config.mode_note))


@agent_app.error
async def on_error(context: TurnContext, error: Exception):
    # Logs to the console. In production this goes to Application Insights.
    print(f"\n [on_turn_error] unhandled error: {error}", file=sys.stderr)
    traceback.print_exc()
    await context.send_activity("The agent hit an error. Nothing was written to the template itself.")
