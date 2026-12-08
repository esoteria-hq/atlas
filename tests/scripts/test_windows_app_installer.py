"""Structural checks for scripts/install-windows/app.ps1 (cross-platform)."""

from tests.scripts.install_ps1_harness import PARTS, SCRIPT, STEPS


def test_windows_app_step_is_wired_and_ascii_safe() -> None:
    app_ps1 = PARTS / "app.ps1"
    assert app_ps1.exists()
    content = app_ps1.read_text(encoding="ascii")
    assert "Get-WindowsApp" in content
    assert "SHA512" in content
    assert '"/S"' in content
    assert "$script:NoApp" in content

    entry = SCRIPT.read_text(encoding="ascii")
    assert '"app"' in entry
    assert "app" in STEPS

    main_ps1 = (PARTS / "main.ps1").read_text(encoding="ascii")
    assert "Get-WindowsApp" in main_ps1
    assert "$script:AppPlace" in main_ps1
