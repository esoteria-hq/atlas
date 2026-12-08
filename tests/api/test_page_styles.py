from tests.api.page_styles import nonce_alone, styles_on

NONCE = "'nonce-Q2FudmFzTm9uY2UxMjM0'"
POLICY = f"default-src 'none'; script-src {NONCE}; style-src {NONCE}"


def test_a_script_tag_in_capitals_without_the_nonce_is_not_run_by_the_nonce_alone() -> None:
    page = '<script nonce="Q2FudmFzTm9uY2UxMjM0"></script><SCRIPT>alert(1)</SCRIPT>'

    assert nonce_alone(page, POLICY) is None


def test_a_style_tag_in_capitals_is_one_the_policy_must_allow() -> None:
    assert styles_on("<STYLE>body{}</STYLE>") == styles_on("<style>body{}</style>")
