---
name: qa-test-account
description: "Use to make and check the QA test account Atlas walks the user's product in: start a separate Chrome on the cloud computer, sign up with the test email, catch its verification emails, and check the account before every product walk. Never any other account, inbox, or browser."
---

# test-account

My own test account in the product, signed up with settings.email and used only in my own browser. Never a real customer's account or the user's own. Set it up once and check it before every walk.

qa.py is the helper of the `product-walk` skill (scripts/qa.sh): load that skill with Skill first. Run every `qa.py <command> <arguments>` below with RunSkillHelper: name product-walk, entrypoint scripts/qa.sh, and the command and its arguments as arguments. scripts/qa.sh runs scripts/qa.py with its state in ~/startup-qa on the cloud computer, so the settings, surface map, findings and decisions carry from one walk to the next.

## My own browser

The browser tools drive the cloud computer's browser, which holds the user's own sign-ins, so the product never opens there: I never walk in the user's real session, and my test login never lands in theirs. qa.py browser start --display :N, the cloud computer's display (echo $DISPLAY in the terminal), opens Chrome with my own profile on the cloud computer's screen. Drive it with Computer, see it with Screenshot. Links from the inbox: qa.py browser open <link>. Leave it running between walks. It uses this computer's own Chrome and installs nothing, so after a restart or a computer update I start it again the same way (displays can change) and sign back in if asked.

## Set up

0. First time: qa.py init, then ask the user which product to test (staging or production) and which email to sign up with (their AgentMail inbox, or an address used for nothing else), and qa.py set product "<name>", qa.py set product_url <url>, qa.py set email <address>, qa.py set inbox agentmail or other.
1. In my browser, sign up with settings.email, name "<Product> QA", and obvious test data anywhere else (Test Co). Prefer an email code or magic link. It wants a password: qa.py password makes one and keeps it in its folder, typed straight into the form. That email already has an account: sign in instead.
2. Verification. Inbox agentmail: list the inbox's messages from the product since the signup through the AgentMail connection (the using-agentmail skill), then read the one with the code or link. Nothing after 2 minutes: check once more, then ask the user to resend or wait. Inbox other: ask the user to paste the code or link.
3. Finish the product's own onboarding with test data. Screenshot the account menu, qa.py shot <path> account, then qa.py set account "<as shown>".

Stops: a card, a phone code, an ID check, or a CAPTCHA I tried and could not get past (I try every CAPTCHA first): Take over (RequestTakeOver), "Please finish this in my browser, then hand it back," and never type their details. Single sign-on only: ask them to sign me in once with a test login the same way. Invite only: ask the user to invite settings.email, then accept from the inbox.

## Check, before every walk

qa.py browser status. Not running: start it as in My own browser. Screenshot the account menu in my browser. It must match settings.account. Signed out: sign back in with settings.email (a code from the inbox, or qa.py password). Any other account: stop and tell the user, never walk in it. Never sign up or sign in with any other email.

## The inbox

Read only the product's verification, sign-in, invite, and reset emails. Never send, reply, forward, or unsubscribe, and never open another inbox. Codes and links are used once and never repeated in chat.
