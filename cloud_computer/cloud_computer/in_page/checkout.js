function findCard(billing) {
  const all = roots(document, []);
  for (const root of all)
    for (const old of root.querySelectorAll('[data-atlas-fill]'))
      old.removeAttribute('data-atlas-fill');
  const skip = /^(hidden|submit|button|checkbox|radio|image|reset|file|password)$/i;
  const fields = [];
  for (const root of all) for (const node of root.querySelectorAll('input, select')) {
    if (node.disabled || node.readOnly || !node.getClientRects().length) continue;
    if (node.tagName === 'INPUT' && skip.test(node.type)) continue;
    fields.push(node);
  }
  const tokens = (node) => String(node.getAttribute('autocomplete') || '').toLowerCase()
    .split(/\s+/);
  const says = (node) => [node.name, node.id, node.getAttribute('aria-label'), node.placeholder,
    ...[...(node.labels || [])].map((label) => label.textContent)].join(' ');
  const card = {
    number: (s) => /card.?(number|num|no\b)|cardnumber|cc-?num/i.test(s),
    cvc: (s) => /cvc|cvv|cvn|csc|security.?code|card.?code|verification/i.test(s),
    exp_month: (s) => /exp/i.test(s) && /month/i.test(s),
    exp_year: (s) => /exp/i.test(s) && /year/i.test(s),
    exp: (s) => /expir|exp.?date|card.?exp|mm.{0,3}yy/i.test(s) && !/month|year/i.test(s),
    name: (s) => /name.?on.?card|card.?holder|cc-?name/i.test(s),
  };
  const autocomplete = {number: 'cc-number', cvc: 'cc-csc', exp_month: 'cc-exp-month',
    exp_year: 'cc-exp-year', exp: 'cc-exp', name: 'cc-name'};
  const address = {line1: 'address-line1', line2: 'address-line2', city: 'address-level2',
    region: 'address-level1', postal_code: 'postal-code', country: 'country'};
  const found = {};
  const claim = (role, field) => {
    field.setAttribute('data-atlas-fill', role);
    found[role] = field.tagName === 'SELECT' ? {kind: 'list'}
      : {kind: 'text', longest: field.maxLength};
  };
  // A role whose field takes no characters (maxlength="0") is claimed again by a card pattern's
  // match: both fields then carry the role, typing goes to the first on the page, and `longest`
  // is the second's.
  const taken = (role) => role in found && found[role].longest !== 0;
  for (const [role, token] of Object.entries(autocomplete)) {
    const field = fields.find((f) => !f.hasAttribute('data-atlas-fill')
      && tokens(f).includes(token));
    if (field) claim(role, field);
  }
  for (const [role, test] of Object.entries(card)) {
    if (taken(role)) continue;
    const field = fields.find((f) => !f.hasAttribute('data-atlas-fill') && test(says(f)));
    if (field) claim(role, field);
  }
  if (billing) for (const [role, token] of Object.entries(address)) {
    const field = fields.find((f) => !f.hasAttribute('data-atlas-fill')
      && tokens(f).some((t) => t === token || (token === 'country' && t === 'country-name'))
      && !tokens(f).includes('shipping') && (f.tagName === 'SELECT' || !f.value));
    if (field) claim('billing_' + role, field);
  }
  return JSON.stringify(found);
}

function choose(role, wanted) {
  const field = marked(role);
  if (!field) return 'no';
  const names = JSON.parse(wanted).map((name) => name.toLowerCase());
  const option = [...field.options].find((option) =>
    names.includes(option.value.trim().toLowerCase())
    || names.includes(option.text.trim().toLowerCase()));
  if (!option) return 'no';
  setValue(field, option.value);
  return 'yes';
}

function outcome() {
  const refusal = /declin|fail|error|invalid|incorrect|insufficient|unable|denied|rejected|expired|not.{0,20}(processed|authori[sz]ed|accepted)/i;
  let error = '';
  for (const root of roots(document, []))
    for (const node of root.querySelectorAll(
        '[role=alert], [aria-live], [class*=error i], [id*=error i]')) {
      const words = (node.innerText || '').trim();
      if (!error && node.getClientRects().length && refusal.test(words))
        error = words.slice(0, 300);
    }
  const done = /thank you|thanks for your (order|purchase)|order (is )?(confirmed|placed|complete)|order (number|#|no)|confirmation (number|#)|payment (successful|received|complete|confirmed)|purchase (complete|confirmed|successful)|receipt/i;
  return JSON.stringify({
    present: Boolean(marked('number') && marked('number').getClientRects().length),
    loaded: document.readyState === 'complete',
    error,
    confirmed: done.test(document.body ? document.body.innerText : ''),
  });
}

function cardPresent() {
  const number = marked('number');
  return number && number.getClientRects().length ? 'yes' : 'no';
}

function atlasFilled(field) {
  return field.hasAttribute('data-atlas-fill');
}

// A page that moved the focus mid-typing leaves some of the number in another field.
function holdsCardNumber(field, number) {
  return field.value.replace(/\D/g, '').includes(number);
}

function clearCard(number) {
  for (const root of roots(document, []))
    for (const field of root.querySelectorAll('input, textarea')) {
      if (field.value && (atlasFilled(field) || holdsCardNumber(field, number)))
        setValue(field, '');
      field.removeAttribute('data-atlas-fill');
    }
  forgetMarks();
  return 'yes';
}
