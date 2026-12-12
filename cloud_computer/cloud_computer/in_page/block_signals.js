function _collectDocuments() {
  const documents = [document];
  for (let i = 0; i < documents.length && documents.length < 64; i += 1) {
    for (const frame of documents[i].querySelectorAll("iframe")) {
      try {
        if (frame.contentDocument) documents.push(frame.contentDocument);
      } catch (_) {
        /* cross-origin frame */
      }
    }
  }
  return documents;
}

function _isInvisibleWidget(element) {
  return /invisible/i.test(element.getAttribute("data-size") || "")
    || !!element.closest(".grecaptcha-badge");
}

function _isVisibleAcrossFrames(element) {
  const options = { opacityProperty: true, visibilityProperty: true };
  if (!element.checkVisibility(options)) return false;
  let view = element.ownerDocument.defaultView;
  while (view && view !== view.parent) {
    try {
      const frame = view.frameElement;
      if (!frame || !frame.checkVisibility(options) || _isInvisibleWidget(frame)) return false;
      view = frame.ownerDocument.defaultView;
    } catch (_) {
      return false;
    }
  }
  return true;
}

function _isShownWidget(element) {
  const view = element.ownerDocument.defaultView;
  const box = element.getBoundingClientRect();
  return _isVisibleAcrossFrames(element)
    && box.width >= 20
    && box.height >= 20
    && box.bottom + view.scrollY > 0
    && box.right + view.scrollX > 0
    && !_isInvisibleWidget(element);
}

function _isStandaloneGate(title, normalizedText, status) {
  const is404 = status === 404
    || (/\b404\b|page not found|\bnot found\b/i.test(title)
      && !/access denied|forbidden|blocked|sign in|log in/i.test(title));
  if (is404 || normalizedText.length > 2200) return false;
  for (const article of document.querySelectorAll("article")) {
    if (((article.innerText || "").trim()).length > 600) return false;
  }
  const paragraphs = document.querySelectorAll("article p, main p").length;
  if (paragraphs >= 4 && normalizedText.length > 700) return false;
  const links = document.querySelectorAll("a[href]").length;
  if (links > 35 && normalizedText.length > 1000) return false;
  return true;
}

function _headingText() {
  const parts = [];
  for (const el of document.querySelectorAll("h1, h2, [role='heading']")) {
    if (_isVisibleAcrossFrames(el)) {
      const text = (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
      if (text) parts.push(text);
    }
    if (parts.length >= 4) break;
  }
  return parts.join(" ");
}

function _detectBotWall(ctx) {
  const { title, normalizedText, headings, status, path, all, frames, standalone } = ctx;
  const combined = `${title} ${normalizedText}`;

  const hasAwsWaf = typeof window.AwsWafIntegration !== "undefined"
    || all("#challenge-container, .aws-waf-captcha, [id*='aws-waf'], script[src*='awswaf.com']").length > 0
    || (standalone && (
      /max challenge attempts exceeded/i.test(normalizedText)
      || (status === 202 && /verify|human|challenge|javascript/i.test(combined))
    ));
  if (hasAwsWaf) return "AWS WAF";

  const hasDataDome = frames.some((frame) => /captcha-delivery\.com/i.test(frame.src || ""))
    || (standalone && (
      all("script[src*='captcha-delivery.com'], script[src*='datadome.co']").length > 0
      || (typeof window.dd === "object" && window.dd !== null && typeof window.dd.cid === "string")
    ));
  if (hasDataDome) return "DataDome";

  const hasImperva = frames.some((frame) => /incapsula|_Incapsula_Resource/i.test(frame.src || ""))
    || (standalone && /request unsuccessful\.?\s*incapsula incident id/i.test(normalizedText));
  if (hasImperva) return "Imperva";

  const hasKasada = standalone && all("script[src*='kpsdk'], [id*='kpsdk']").length > 0;
  if (hasKasada) return "Kasada";

  const hasQrator = path.includes("/firewallcaptcha")
    || (standalone && /\bqrator\b/i.test(combined) && /security|check|captcha|verify/i.test(combined));
  if (hasQrator) return "Qrator";

  const hasSiteGround = /\/\.well-known\/(?:sg)?captcha/i.test(path)
    || (standalone && /robot challenge screen/i.test(combined));
  if (hasSiteGround) return "SiteGround";

  const hasArkose = frames.some((frame) =>
    /(?:arkoselabs|funcaptcha)\.com/i.test(frame.src || "") && _isShownWidget(frame))
    || all("#arkose, #funcaptcha, [data-arkose], .arkose-challenge").some((el) =>
      _isVisibleAcrossFrames(el));
  if (hasArkose) return "Arkose";

  const hasGeeTest = frames.some((frame) =>
    /geetest\.com/i.test(frame.src || "") && _isShownWidget(frame))
    || all(".geetest_panel, .geetest_widget, .geetest_popup_box").some((el) =>
      _isVisibleAcrossFrames(el));
  if (hasGeeTest) return "GeeTest";

  if (!standalone) return "";

  if (/vercel security checkpoint/i.test(combined)) return "Vercel Security Checkpoint";

  if (
    /you don't have permission to access/i.test(normalizedText)
    || /provisioned request rate has been exceeded/i.test(normalizedText)
    || /ip address is blocked/i.test(normalizedText)
    || /the requested page cannot be accessed/i.test(normalizedText)
    || /bot oder mensch\?/i.test(combined)
    || /robot eller ikke\?/i.test(combined)
  ) {
    return "Akamai";
  }

  if (/request rejected/i.test(combined) && /the requested url was rejected/i.test(normalizedText)) {
    return "F5-ASM";
  }

  if (
    /client challenge/i.test(title)
    || (status === 406 && /fastly|client challenge|not acceptable|verify|blocked/i.test(combined))
  ) {
    return "Fastly";
  }

  if (
    /your browsing activity has been paused/i.test(normalizedText)
    || (/before we continue/i.test(combined) && /press\s*&\s*hold|human|robot|verify/i.test(normalizedText))
    || (/press\s*&\s*hold/i.test(normalizedText) && /human|robot|verify|confirm/i.test(normalizedText))
  ) {
    return "HUMAN";
  }

  if (
    /enter the characters you see below/i.test(normalizedText)
    || /sorry, we just need to make sure you're not a robot/i.test(normalizedText)
  ) {
    return "Amazon robot check";
  }

  if (/\baccess denied\b/i.test(title) || /\baccess denied\b/i.test(headings)) return "Access Denied";
  if (/unusual traffic/i.test(normalizedText)) return "Unusual traffic";
  if (/verify you are human|verify that you are human|are you a robot|human verification/i.test(combined)) {
    return "Verify you are human";
  }
  if (/rate limit exceeded|too many requests/i.test(combined)) return "Rate limit exceeded";
  if (
    (status === 406 || status === 503)
    && (/access denied|blocked|unavailable|security|challenge|temporarily|rate limit|bot|verify/i.test(combined)
      || normalizedText.length < 300)
  ) {
    return `HTTP ${status}`;
  }
  return "";
}

function _nonAuthBodyChars() {
  if (!document.body) return 0;
  let total = 0;
  const skip = new Set(["FORM", "HEADER", "NAV", "FOOTER", "SCRIPT", "STYLE", "NOSCRIPT"]);
  const walk = (node) => {
    for (const child of node.childNodes) {
      if (child.nodeType === 3) {
        total += (child.nodeValue || "").replace(/\s+/g, " ").trim().length;
      } else if (child.nodeType === 1) {
        if (skip.has(child.tagName)) continue;
        if (child.checkVisibility({ opacityProperty: true, visibilityProperty: true })) {
          walk(child);
        }
      }
    }
  };
  walk(document.body);
  return total;
}

function _detectLoginWall(ctx) {
  const { title, headings, path, all, standalone } = ctx;
  if (!standalone) return "";

  const visiblePasswords = all('input[type="password"]').some((el) => _isVisibleAcrossFrames(el));
  const visibleAccountInputs = all(
    'input[type="email"], input[autocomplete="username"], input[name*="email" i], input[name*="user" i]'
  ).some((el) => _isVisibleAcrossFrames(el));
  const authButtons = all('button, input[type="submit"], a[role="button"]').filter((el) => {
    if (!_isVisibleAcrossFrames(el)) return false;
    const label = (el.innerText || el.value || el.getAttribute("aria-label") || "").trim();
    return /\b(?:sign\s*in|log\s*in|continue\s+with\s+(?:google|microsoft|apple|github|sso|okta)|single\s*sign[- ]?on|sso)\b/i.test(label);
  });
  const hasAuthControl = visiblePasswords
    || (visibleAccountInputs && authButtons.length > 0)
    || authButtons.some((el) =>
      /continue\s+with|single\s*sign[- ]?on|\bsso\b/i.test(
        (el.innerText || el.value || el.getAttribute("aria-label") || "").trim()
      )
    );
  if (!hasAuthControl) return "";

  const authPath = /(?:^|\/)(?:login|log-in|signin|sign-in|auth|authenticate|sso|oauth|session\/new|accounts\/login)(?:\/|\.html|$)/i.test(path);
  const authTitle = /\b(?:sign\s*in|log\s*in|login|single\s*sign[- ]?on|sso|authenticate|member\s*login|account\s*sign[- ]?in)\b/i.test(`${title} ${headings}`);
  if (!authPath && !authTitle) return "";
  if (_nonAuthBodyChars() > 400) return "";

  return (title || headings || "Sign in required").trim().slice(0, 120);
}

function detectBlockSignals() {
  const title = document.title || "";
  const documents = _collectDocuments();
  const all = (selector) => documents.flatMap((inside) => [...inside.querySelectorAll(selector)]);
  const frames = all("iframe");
  const cloudflare = /just a moment|attention required/i.test(title)
    || all("#challenge-form, #cf-challenge-running, .cf-browser-verification").length > 0
    || frames.some((frame) =>
      (frame.src || "").includes("challenges.cloudflare.com/cdn-cgi/challenge-platform"));
  const widgets = [
    ["reCAPTCHA", ".g-recaptcha", "recaptcha"],
    ["hCaptcha", ".h-captcha", "hcaptcha"],
    ["Turnstile", ".cf-turnstile", "turnstile"],
    ["HUMAN", "#px-captcha", "px-captcha"],
  ];
  const widget = widgets.find(([, selector, source]) =>
    all(selector).some((element) => _isVisibleAcrossFrames(element) && !_isInvisibleWidget(element))
    || frames.some((frame) => (frame.src || "").includes(source)
      && !/[?&]size=invisible/.test(frame.src) && _isShownWidget(frame)));
  const navigation = performance.getEntriesByType("navigation")[0];
  const status = (navigation && navigation.responseStatus) || 0;
  const host = (location && location.hostname || "").toLowerCase();
  const path = (location && location.pathname || "").toLowerCase();
  const bodyText = (document.body && document.body.innerText) || "";
  const ddgAnomaly = (host === "duckduckgo.com" || host.endsWith(".duckduckgo.com")) && (
    status === 202
    || all(".anomaly-modal, #anomaly-modal, .anomaly-modal__puzzle").length > 0
    || /bots use duckduckgo|select all squares containing a duck/i.test(bodyText)
  );
  const captcha = widget ? widget[0] : (ddgAnomaly ? "DuckDuckGo" : "");
  const normalizedText = bodyText.replace(/\s+/g, " ").trim();
  const headings = _headingText();
  const standalone = _isStandaloneGate(title, normalizedText, status);
  const ctx = { title, normalizedText, headings, status, path, all, frames, standalone };
  const botWall = cloudflare || captcha ? "" : _detectBotWall(ctx);
  const loginWall = cloudflare || captcha || botWall ? "" : _detectLoginWall(ctx);
  return JSON.stringify({
    title,
    cloudflare,
    captcha,
    status,
    bot_wall: botWall,
    login_wall: loginWall,
  });
}
