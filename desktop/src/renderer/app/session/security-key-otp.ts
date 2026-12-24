// Guard against accidental hardware security key (YubiKey) one-time password presses in chat.

const SECURITY_KEY_OTP = /^[cbdefghijklnrtuv]{44}$/i;

/** Whether `text` (trimmed) looks like a 44-character ModHex hardware security key OTP. */
export function isSecurityKeyOtp(text: string): boolean {
  return SECURITY_KEY_OTP.test(text.trim());
}
