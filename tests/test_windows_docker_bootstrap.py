"""Regression tests for first-run Docker Desktop on PowerShell 5.1."""
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "PS1.ps1").read_text(encoding="utf-8-sig")


def test_docker_info_probe_is_quiet_and_nonterminating():
    assert "function Test-PS1DockerEngine" in SRC
    assert "docker info 1>NUL 2>NUL" in SRC
    assert "docker info *> $null" not in SRC
    assert "($LASTEXITCODE -eq 0)" in SRC


def test_docker_desktop_is_started_and_engine_waited_for():
    assert "Start-Process -FilePath $desktop" in SRC
    assert "if (Test-PS1DockerEngine)" in SRC
    assert "Start-Sleep -Seconds 2" in SRC
    assert "Docker Engine is running." in SRC


def test_new_install_path_and_first_run_failures_are_understandable():
    assert "winget install -e --id Docker.DockerDesktop" in SRC
    assert "license/onboarding prompts" in SRC
    assert "WSL 2" in SRC
    assert "SAME PS1.bat again" in SRC
