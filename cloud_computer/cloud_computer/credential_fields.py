"""Shared credential-control identity rules; their scripts never return field values."""

import json

CONTROLS = (
    'input,textarea,select,[contenteditable]:not([contenteditable="false" i]),'
    "[role=textbox],[role=searchbox],[role=combobox],[data-secret]"
)
# Controls no one types in. A hidden input holds what the page itself put there (a sign-in form's
# authenticity_token or timestamp_secret on GitHub), never the user's words; counted, every such
# sign-in page read as filled and Hand back was refused with nothing typed (2026-10-21).
NON_INPUT = (
    "button,input[type=button],input[type=submit],input[type=reset],"
    "input[type=checkbox],input[type=radio],input[type=hidden]"
)
CARD_FIELD = (
    "cc-?(number|num|csc|exp)|card.?(number|num|code|cvc|cvv|security|verification|exp)|"
    "cvc|cvv|cvn|csc|expiry|exp.?date"
)
SENSITIVE = (
    "password|passphrase|otp|one.?time|verification.?code|secret|token|security.?code|"
    "api.?key|access.?key|client.?key|csrf|xsrf|" + CARD_FIELD
)
IDENTITY = (
    "const sensitive = new RegExp("
    + json.dumps(SENSITIVE)
    + ", 'i');\n"
    + """function fieldName(node) {
 return [node.name, node.id, node.getAttribute('aria-label'), node.getAttribute('placeholder'),
   ...[...(node.labels || [])].map(label => label.textContent)]
   .filter(value => typeof value === 'string' && value.trim()).join(' ');
}
function protectedField(node) {
 return node.hasAttribute('data-secret') || sensitive.test(
   [node.type, fieldName(node), node.autocomplete].join(' '));
}
"""
)
# `secretField(node)`: a protected field someone types in, whose value is never shown, only
# whether it holds anything (Grok Bot's driver writes value="<redacted>" for a secret field
# holding anything and no value for an empty one, sand-browser-driver.mjs:1686-1702).
SECRET = (
    IDENTITY
    + "function secretField(node) {\n return protectedField(node) && (!node.matches('"
    + NON_INPUT
    + "') || node.hasAttribute('data-secret'));\n}\n"
)
# Called on a field, `own` when a private fill typed in it: "plain" for a field that isn't secret,
# else whether it holds anything, by its length alone.
HOLDS = (
    "function(own) {\n" + SECRET + " if (!own && !secretField(this)) return 'plain';\n"
    " return String(this.value || '').length ? 'filled' : 'empty';\n}"
)
