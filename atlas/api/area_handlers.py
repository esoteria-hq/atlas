"""The /ws methods each area answers from its own handler module (its `*_ANSWERS` tuple of
`answered_by(contract, handler)`): ws.HANDLERS is built from these and ws.py's own."""

from atlas.api.admin_links import INVITE_ANSWERS
from atlas.api.approval_editing import EDITING_ANSWERS
from atlas.api.approval_revise import REVISE_ANSWERS
from atlas.api.approval_ws_handlers import APPROVAL_WS_ANSWERS
from atlas.api.artifacts import ARTIFACT_ANSWERS
from atlas.api.audio_handlers import AUDIO_ANSWERS
from atlas.api.auto_review_handlers import AUTO_REVIEW_ANSWERS
from atlas.api.auto_review_numbers_handlers import AUTO_REVIEW_NUMBERS_ANSWERS
from atlas.api.brief_handlers import BRIEF_ANSWERS
from atlas.api.bringing_handlers import BRINGING_ANSWERS
from atlas.api.browser_health import BROWSER_HEALTH_ANSWERS
from atlas.api.campaigns import CAMPAIGN_ANSWERS
from atlas.api.can_handlers import CAN_ANSWERS
from atlas.api.canvases import CANVAS_ANSWERS
from atlas.api.card_value import CARD_VALUE_ANSWERS
from atlas.api.cart_handlers import CART_ANSWERS
from atlas.api.cloud_secret_handlers import CLOUD_SECRET_ANSWERS
from atlas.api.code_git_handlers import CODE_GIT_ANSWERS
from atlas.api.code_import_handlers import CODE_IMPORT_ANSWERS
from atlas.api.code_session_handlers import CODE_SESSION_ANSWERS
from atlas.api.coding_harness_handlers import CODING_HARNESS_ANSWERS
from atlas.api.coding_job_actions import CODING_JOB_ACTION_ANSWERS
from atlas.api.coding_job_cards import CODING_JOB_ANSWERS
from atlas.api.commerce_handlers import COMMERCE_ANSWERS
from atlas.api.compose_submit import COMPOSE_ANSWERS
from atlas.api.connect_cards import CONNECT_CARD_ANSWERS
from atlas.api.connection_handlers import CONNECTION_ANSWERS
from atlas.api.costs import COST_ANSWERS
from atlas.api.custom_mcp_handlers import MCP_ANSWERS
from atlas.api.day_starters import STARTER_ANSWERS
from atlas.api.decision_handlers import DECISION_ANSWERS
from atlas.api.desktop_beat_handlers import DESKTOP_ANSWERS
from atlas.api.desktop_glance_handlers import GLANCE_ANSWERS
from atlas.api.discovery_handlers import DISCOVERY_ANSWERS
from atlas.api.docs import DOC_ANSWERS
from atlas.api.embedding_handlers import EMBEDDING_ANSWERS
from atlas.api.feedback_handlers import FEEDBACK_ANSWERS
from atlas.api.feeds import FEED_ANSWERS
from atlas.api.file_reads import FILE_READ_ANSWERS
from atlas.api.files_reach_handlers import FILES_REACH_ANSWERS
from atlas.api.finance_picture import FINANCE_PICTURE_ANSWERS
from atlas.api.financial import FINANCIAL_ANSWERS
from atlas.api.github import GITHUB_ANSWERS
from atlas.api.image_handlers import IMAGE_ANSWERS
from atlas.api.link_titles import LINK_TITLE_ANSWERS
from atlas.api.mac_app_grant_handlers import MAC_APP_GRANT_ANSWERS
from atlas.api.mac_execution_handlers import MAC_EXECUTION_ANSWERS
from atlas.api.mac_file_reads import MAC_FILE_READ_ANSWERS
from atlas.api.mcp_app_cards import MCP_APP_ANSWERS
from atlas.api.meeting_chat import MEETING_CHAT_ANSWERS
from atlas.api.meeting_handlers import MEETING_ANSWERS
from atlas.api.memory_edit_handlers import MEMORY_EDIT_ANSWERS
from atlas.api.memory_forget import MEMORY_FORGET_ANSWERS
from atlas.api.memory_handlers import MEMORY_ANSWERS
from atlas.api.memory_import import MEMORY_IMPORT_ANSWERS
from atlas.api.message_files import MESSAGE_FILE_ANSWERS
from atlas.api.model_health import MODEL_HEALTH_ANSWERS
from atlas.api.model_key_handlers import MODEL_KEY_ANSWERS
from atlas.api.model_setup_cards import MODEL_SETUP_CARD_ANSWERS
from atlas.api.month_worth import WORTH_ANSWERS
from atlas.api.network_security import NETWORK_SECURITY_ANSWERS
from atlas.api.notifications import NOTIFICATION_ANSWERS
from atlas.api.offer_handlers import OFFER_ANSWERS
from atlas.api.onepassword_broker import ONEPASSWORD_ANSWERS
from atlas.api.open_item_list import OPEN_ITEM_ANSWERS
from atlas.api.own_app_handlers import OWN_APP_ANSWERS
from atlas.api.page_chat import PAGE_ASK_ANSWERS
from atlas.api.page_suggestions import PAGE_SUGGESTION_ANSWERS
from atlas.api.passkey_handlers import PASSKEY_ANSWERS
from atlas.api.permission_level_handlers import PERMISSION_LEVEL_ANSWERS
from atlas.api.plan_usage_handlers import USAGE_ANSWERS
from atlas.api.playbooks import PLAYBOOK_ANSWERS
from atlas.api.prospect_lists import PROSPECT_LIST_ANSWERS
from atlas.api.references_handlers import REFERENCE_ANSWERS
from atlas.api.rep_handlers import REP_ANSWERS
from atlas.api.request_keys import REQUEST_KEY_ANSWERS
from atlas.api.research import RESEARCH_ANSWERS
from atlas.api.rolodex_pages import ROLODEX_PAGE_ANSWERS
from atlas.api.routine_handlers import ROUTINE_ANSWERS
from atlas.api.routine_resilience import ROUTINE_RESILIENCE_ANSWERS
from atlas.api.safety_handlers import SAFETY_ANSWERS
from atlas.api.saved_logins import SAVED_LOGIN_ANSWERS
from atlas.api.screen_control import SCREEN_ANSWERS
from atlas.api.screen_webauthn import SCREEN_WEBAUTHN_ANSWERS
from atlas.api.secret_requests import SECRET_REQUEST_ANSWERS
from atlas.api.secure_forms import SECURE_FORM_ANSWERS
from atlas.api.sent_once import SENT_ONCE_ANSWERS
from atlas.api.shares import SHARE_ANSWERS
from atlas.api.skills import SKILL_ANSWERS
from atlas.api.source_handlers import SOURCE_ANSWERS
from atlas.api.speech_handlers import SPEECH_ANSWERS
from atlas.api.ssh_device_handlers import CODE_DEVICE_ANSWERS
from atlas.api.suggestion_events import SUGGESTION_EVENT_ANSWERS
from atlas.api.sync_handlers import SYNC_ANSWERS
from atlas.api.task_methods import TASK_ANSWERS
from atlas.api.teaching import TEACHING_ANSWERS
from atlas.api.teammate_code_cards import TEAMMATE_CODE_ANSWERS
from atlas.api.teammate_handlers import TEAMMATE_ANSWERS
from atlas.api.teammate_outcomes import TEAMMATE_OUTCOME_ANSWERS
from atlas.api.text_send_handlers import TEXT_SEND_ANSWERS
from atlas.api.trail_handlers import TRAIL_ANSWERS
from atlas.api.transcript_handlers import TRANSCRIPT_ANSWERS
from atlas.api.vault_handlers import VAULT_ANSWERS
from atlas.api.video_handlers import VIDEO_ANSWERS
from atlas.api.voice_memos import VOICE_MEMO_ANSWERS
from atlas.api.web_search_handlers import WEB_SEARCH_ANSWERS
from atlas.api.webhook_handlers import WEBHOOK_ANSWERS
from atlas.api.write_up_handlers import WRITE_UP_ANSWERS

AREA_ANSWERS = (
    *INVITE_ANSWERS,
    *EDITING_ANSWERS,
    *REVISE_ANSWERS,
    *APPROVAL_WS_ANSWERS,
    *ARTIFACT_ANSWERS,
    *AUTO_REVIEW_ANSWERS,
    *AUTO_REVIEW_NUMBERS_ANSWERS,
    *BRIEF_ANSWERS,
    *BRINGING_ANSWERS,
    *CAMPAIGN_ANSWERS,
    *CAN_ANSWERS,
    *CANVAS_ANSWERS,
    *CARD_VALUE_ANSWERS,
    *CART_ANSWERS,
    *COMMERCE_ANSWERS,
    *CLOUD_SECRET_ANSWERS,
    *CODING_HARNESS_ANSWERS,
    *CODE_SESSION_ANSWERS,
    *CODE_GIT_ANSWERS,
    *CODE_IMPORT_ANSWERS,
    *CODE_DEVICE_ANSWERS,
    *MODEL_KEY_ANSWERS,
    *USAGE_ANSWERS,
    *WEB_SEARCH_ANSWERS,
    *IMAGE_ANSWERS,
    *VIDEO_ANSWERS,
    *AUDIO_ANSWERS,
    *COMPOSE_ANSWERS,
    *CONNECT_CARD_ANSWERS,
    *MODEL_SETUP_CARD_ANSWERS,
    *CONNECTION_ANSWERS,
    *COST_ANSWERS,
    *MCP_ANSWERS,
    *DECISION_ANSWERS,
    *DESKTOP_ANSWERS,
    *FEEDBACK_ANSWERS,
    *GLANCE_ANSWERS,
    *DISCOVERY_ANSWERS,
    *EMBEDDING_ANSWERS,
    *DOC_ANSWERS,
    *FEED_ANSWERS,
    *FILE_READ_ANSWERS,
    *FILES_REACH_ANSWERS,
    *FINANCE_PICTURE_ANSWERS,
    *FINANCIAL_ANSWERS,
    *GITHUB_ANSWERS,
    *LINK_TITLE_ANSWERS,
    *MAC_APP_GRANT_ANSWERS,
    *MAC_EXECUTION_ANSWERS,
    *MAC_FILE_READ_ANSWERS,
    *MCP_APP_ANSWERS,
    *MEETING_CHAT_ANSWERS,
    *MEETING_ANSWERS,
    *MEMORY_EDIT_ANSWERS,
    *MEMORY_FORGET_ANSWERS,
    *MEMORY_IMPORT_ANSWERS,
    *MEMORY_ANSWERS,
    *MESSAGE_FILE_ANSWERS,
    *MODEL_HEALTH_ANSWERS,
    *BROWSER_HEALTH_ANSWERS,
    *WORTH_ANSWERS,
    *NETWORK_SECURITY_ANSWERS,
    *NOTIFICATION_ANSWERS,
    *OFFER_ANSWERS,
    *OPEN_ITEM_ANSWERS,
    *OWN_APP_ANSWERS,
    *PAGE_ASK_ANSWERS,
    *PAGE_SUGGESTION_ANSWERS,
    *STARTER_ANSWERS,
    *SUGGESTION_EVENT_ANSWERS,
    *PASSKEY_ANSWERS,
    *PERMISSION_LEVEL_ANSWERS,
    *PLAYBOOK_ANSWERS,
    *PROSPECT_LIST_ANSWERS,
    *REFERENCE_ANSWERS,
    *REP_ANSWERS,
    *REQUEST_KEY_ANSWERS,
    *RESEARCH_ANSWERS,
    *ROLODEX_PAGE_ANSWERS,
    *ROUTINE_ANSWERS,
    *ROUTINE_RESILIENCE_ANSWERS,
    *SAFETY_ANSWERS,
    *SAVED_LOGIN_ANSWERS,
    *CODING_JOB_ANSWERS,
    *CODING_JOB_ACTION_ANSWERS,
    *SCREEN_ANSWERS,
    *SCREEN_WEBAUTHN_ANSWERS,
    *SECRET_REQUEST_ANSWERS,
    *ONEPASSWORD_ANSWERS,
    *SECURE_FORM_ANSWERS,
    *SENT_ONCE_ANSWERS,
    *SHARE_ANSWERS,
    *SKILL_ANSWERS,
    *SOURCE_ANSWERS,
    *SPEECH_ANSWERS,
    *SYNC_ANSWERS,
    *TASK_ANSWERS,
    *TEACHING_ANSWERS,
    *TEAMMATE_ANSWERS,
    *TEAMMATE_CODE_ANSWERS,
    *TEAMMATE_OUTCOME_ANSWERS,
    *TEXT_SEND_ANSWERS,
    *TRAIL_ANSWERS,
    *TRANSCRIPT_ANSWERS,
    *VAULT_ANSWERS,
    *VOICE_MEMO_ANSWERS,
    *WEBHOOK_ANSWERS,
    *WRITE_UP_ANSWERS,
)
