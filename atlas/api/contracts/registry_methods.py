"""Every /ws method's contract, by name: the areas' tuples of contracts (`registry_<area>.py`),
joined by `by_name`, which refuses a name declared twice."""

from atlas.api.contracts.registry_approval_editing import EDITING_METHODS
from atlas.api.contracts.registry_approvals import APPROVAL_METHODS
from atlas.api.contracts.registry_atlas_mailboxes import ATLAS_MAILBOX_METHODS
from atlas.api.contracts.registry_auto_review import AUTO_REVIEW_METHODS
from atlas.api.contracts.registry_auto_review_numbers import AUTO_REVIEW_NUMBERS_METHODS
from atlas.api.contracts.registry_balance import BALANCE_METHODS
from atlas.api.contracts.registry_briefs import BRIEF_METHODS
from atlas.api.contracts.registry_bringing import BRINGING_METHODS
from atlas.api.contracts.registry_campaigns import CAMPAIGN_METHODS
from atlas.api.contracts.registry_can import CAN_METHODS
from atlas.api.contracts.registry_chat import CHAT_METHODS
from atlas.api.contracts.registry_cloud_secrets import CLOUD_SECRET_METHODS
from atlas.api.contracts.registry_coding_harnesses import CODING_HARNESS_METHODS
from atlas.api.contracts.registry_compose import COMPOSE_METHODS
from atlas.api.contracts.registry_connections import CONNECTION_METHODS
from atlas.api.contracts.registry_custom_mcp import MCP_METHODS
from atlas.api.contracts.registry_decision import DECISION_METHODS
from atlas.api.contracts.registry_desktop import DESKTOP_METHODS
from atlas.api.contracts.registry_embeddings import EMBEDDING_METHODS
from atlas.api.contracts.registry_feedback import FEEDBACK_METHODS
from atlas.api.contracts.registry_files import FILE_METHODS
from atlas.api.contracts.registry_finance import FINANCE_METHODS
from atlas.api.contracts.registry_image import IMAGE_METHODS
from atlas.api.contracts.registry_linkedin import LINKEDIN_METHODS
from atlas.api.contracts.registry_mac_app_grants import MAC_APP_GRANT_METHODS
from atlas.api.contracts.registry_mac_execution import MAC_EXECUTION_METHODS
from atlas.api.contracts.registry_mac_file_reads import MAC_FILE_READ_METHODS
from atlas.api.contracts.registry_meetings import MEETING_METHODS
from atlas.api.contracts.registry_memory import MEMORY_METHODS
from atlas.api.contracts.registry_model_key import MODEL_KEY_METHODS
from atlas.api.contracts.registry_offers import OFFER_METHODS
from atlas.api.contracts.registry_open_items import OPEN_ITEM_METHODS
from atlas.api.contracts.registry_pages import PAGE_METHODS
from atlas.api.contracts.registry_passkeys import PASSKEY_METHODS
from atlas.api.contracts.registry_permission_levels import PERMISSION_LEVEL_METHODS
from atlas.api.contracts.registry_playbooks import PLAYBOOK_METHODS
from atlas.api.contracts.registry_prospect_lists import PROSPECT_LIST_METHODS
from atlas.api.contracts.registry_rep import REP_METHODS
from atlas.api.contracts.registry_research import RESEARCH_METHODS
from atlas.api.contracts.registry_revise import REVISE_METHODS
from atlas.api.contracts.registry_rolodex_pages import ROLODEX_PAGES_METHODS
from atlas.api.contracts.registry_routines import ROUTINE_METHODS
from atlas.api.contracts.registry_safety import SAFETY_METHODS
from atlas.api.contracts.registry_screen import SCREEN_METHODS
from atlas.api.contracts.registry_sessions import SESSION_METHODS
from atlas.api.contracts.registry_skills import SKILL_METHODS
from atlas.api.contracts.registry_speech import SPEECH_METHODS
from atlas.api.contracts.registry_tasks import TASK_METHODS
from atlas.api.contracts.registry_text_sends import TEXT_SEND_METHODS
from atlas.api.contracts.registry_trail import TRAIL_METHODS
from atlas.api.contracts.registry_types import by_name
from atlas.api.contracts.registry_vault import VAULT_METHODS
from atlas.api.contracts.registry_web_search import WEB_SEARCH_METHODS
from atlas.api.contracts.registry_webhooks import WEBHOOK_METHODS
from atlas.api.contracts.registry_worth import WORTH_METHODS
from atlas.api.contracts.registry_write_ups import WRITE_UP_METHODS

METHODS = by_name(
    *EDITING_METHODS,
    *APPROVAL_METHODS,
    *ATLAS_MAILBOX_METHODS,
    *AUTO_REVIEW_METHODS,
    *AUTO_REVIEW_NUMBERS_METHODS,
    *BALANCE_METHODS,
    *BRIEF_METHODS,
    *BRINGING_METHODS,
    *CAMPAIGN_METHODS,
    *CAN_METHODS,
    *CHAT_METHODS,
    *CLOUD_SECRET_METHODS,
    *CODING_HARNESS_METHODS,
    *MODEL_KEY_METHODS,
    *WEB_SEARCH_METHODS,
    *IMAGE_METHODS,
    *COMPOSE_METHODS,
    *CONNECTION_METHODS,
    *MCP_METHODS,
    *DECISION_METHODS,
    *DESKTOP_METHODS,
    *EMBEDDING_METHODS,
    *FEEDBACK_METHODS,
    *FILE_METHODS,
    *FINANCE_METHODS,
    *LINKEDIN_METHODS,
    *MAC_APP_GRANT_METHODS,
    *MAC_EXECUTION_METHODS,
    *MAC_FILE_READ_METHODS,
    *MEETING_METHODS,
    *MEMORY_METHODS,
    *OFFER_METHODS,
    *OPEN_ITEM_METHODS,
    *PAGE_METHODS,
    *PASSKEY_METHODS,
    *PERMISSION_LEVEL_METHODS,
    *PLAYBOOK_METHODS,
    *PROSPECT_LIST_METHODS,
    *REP_METHODS,
    *RESEARCH_METHODS,
    *REVISE_METHODS,
    *ROLODEX_PAGES_METHODS,
    *ROUTINE_METHODS,
    *SAFETY_METHODS,
    *SCREEN_METHODS,
    *SESSION_METHODS,
    *SKILL_METHODS,
    *SPEECH_METHODS,
    *TASK_METHODS,
    *TEXT_SEND_METHODS,
    *TRAIL_METHODS,
    *VAULT_METHODS,
    *WEBHOOK_METHODS,
    *WORTH_METHODS,
    *WRITE_UP_METHODS,
)
