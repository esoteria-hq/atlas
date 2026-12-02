# GitHub Hand back compares login cookies

Comparing the entire saved browser snapshot rejected an unchanged GitHub sign-in after normal
page activity. For https://github.com only, compare its documented login cookies and account
markers when a nonempty secure HttpOnly root user_session is present, allowing temporary
framework cookies and local storage to change; retain the full comparison for other sites or
when that protected login cookie is absent.

[GitHub documents](https://docs.github.com/en/site-policy/privacy-policies/github-cookies)
user_session as its login cookie and _gh_sess as temporary application state. Changing a login
cookie or account marker, signing out, or losing cookie protection still requires explicit
confirmation. Every recognized login-cookie path and protection flag participates, including
more-specific cookies alongside the protected root anchor. This comparison establishes consistency with a selected session, not server-side
authentication. A genuinely rotated login token may still need confirmation. Origin checks,
credential auditing, private control and explicit task-to-task reuse remain enforced.
