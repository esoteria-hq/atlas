function managerFilled(key) {
  const field = marked(key);
  if (!field) return JSON.stringify({username: false, password: false, passwords: 0, otp: false, otps: 0});
  const shown = (node) => node.getClientRects().length > 0;
  const inputs = [...(field.form || field.getRootNode()).querySelectorAll('input')].filter(shown);
  const holds = (node) => String(node.value || '').length > 0;
  const otpHint = /(?:otp|totp|2fa|mfa|one[-_\s]?time|auth(?:enticator)?[-_\s]?code|verification[-_\s]?code|security[-_\s]?code)/i;
  const isOtpHint = (node) => {
    if (String(node.autocomplete || '').toLowerCase() === 'one-time-code') return true;
    const label = [node.name, node.id, node.placeholder, node.getAttribute('aria-label') || ''].join(' ');
    return otpHint.test(label);
  };
  const singleChar = (node) => node.type !== 'password' && node.maxLength === 1;
  const splitBoxes = inputs.filter(singleChar);
  const isSplitOtp = singleChar(field) && splitBoxes.length >= 4 && splitBoxes.length <= 8;
  const passwords = inputs.filter((node) => node.type === 'password' && holds(node));
  passwords.forEach((node, at) => node.setAttribute('data-atlas-fill', `${key}-password-${at}`));
  const otpSet = new Set(inputs.filter((node) => node.type !== 'password' && isOtpHint(node) && holds(node)));
  if (isSplitOtp) {
    for (const box of splitBoxes) {
      if (holds(box)) otpSet.add(box);
    }
  }
  const otps = [...otpSet];
  otps.forEach((node, at) => node.setAttribute('data-atlas-fill', `${key}-otp-${at}`));
  const names = /^(text|email|tel)$/i;
  return JSON.stringify({
    username: inputs.some((node) => names.test(node.type) && !otpSet.has(node) && holds(node)),
    password: passwords.length > 0,
    passwords: passwords.length,
    otp: otps.length > 0,
    otps: otps.length,
  });
}

function markedValue(key) {
  const field = marked(key);
  return field ? field.value : '';
}
