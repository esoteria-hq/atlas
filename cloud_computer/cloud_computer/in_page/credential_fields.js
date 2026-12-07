const sensitive = /password|passphrase|otp|one.?time|verification.?code|secret|token|security.?code|api.?key|access.?key|client.?key|csrf|xsrf|cc-?(number|num|csc|exp)|card.?(number|num|code|cvc|cvv|security|verification|exp)|cvc|cvv|cvn|csc|expiry|exp.?date/i;
const controls = 'input,textarea,select,[contenteditable]:not([contenteditable="false" i]),'
  + '[role=textbox],[role=searchbox],[role=combobox],[data-secret]';
// A hidden input holds what the page put there (GitHub's authenticity_token), not the user's words.
const nonInput = 'button,input[type=button],input[type=submit],input[type=reset],'
  + 'input[type=checkbox],input[type=radio],input[type=hidden]';

function fieldName(node) {
  return [node.name, node.id, node.getAttribute('aria-label'), node.getAttribute('placeholder'),
    ...[...(node.labels || [])].map(label => label.textContent)]
    .filter(value => typeof value === 'string' && value.trim()).join(' ');
}

function protectedField(node) {
  return node.hasAttribute('data-secret') || sensitive.test(
    [node.type, fieldName(node), node.autocomplete].join(' '));
}

function secretField(node) {
  return protectedField(node) && (!node.matches(nonInput) || node.hasAttribute('data-secret'));
}

function holdsSecret(own) {
  if (!own && !secretField(this)) return 'plain';
  return String(this.value || '').length ? 'filled' : 'empty';
}

function sensitiveElement() {
  return protectedField(this) ? 'yes' : 'no';
}
