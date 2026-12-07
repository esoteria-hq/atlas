function managerFilled(key) {
  const field = marked(key);
  if (!field) return JSON.stringify({username: false, password: false, passwords: 0});
  const shown = (node) => node.getClientRects().length > 0;
  const inputs = [...(field.form || field.getRootNode()).querySelectorAll('input')].filter(shown);
  const holds = (node) => String(node.value || '').length > 0;
  const passwords = inputs.filter((node) => node.type === 'password' && holds(node));
  passwords.forEach((node, at) => node.setAttribute('data-atlas-fill', `${key}-password-${at}`));
  const names = /^(text|email|tel)$/i;
  return JSON.stringify({
    username: inputs.some((node) => names.test(node.type) && holds(node)),
    password: passwords.length > 0,
    passwords: passwords.length,
  });
}

function markedValue(key) {
  const field = marked(key);
  return field ? field.value : '';
}
