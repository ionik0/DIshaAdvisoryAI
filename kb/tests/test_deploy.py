"""The deploy files keep their safety settings (Slice 7c). Reads the files only: no Docker here, so
a real build is still checked on the server."""

import re
from pathlib import Path

import pytest
import yaml

KB = Path(__file__).resolve().parents[1]
COMPOSE = yaml.safe_load((KB / "deploy/compose.kb.yml").read_text("utf-8"))
SERVICES = COMPOSE["services"]
DOCKERFILE = (KB / "Dockerfile").read_text("utf-8")
IGNORE = [line for line in (KB / ".dockerignore").read_text("utf-8").splitlines()
          if line and not line.startswith("#")]


def mounts(service: str) -> dict[str, dict]:
    return {volume["target"]: volume for volume in SERVICES[service]["volumes"]}


def test_images_are_pinned_by_digest() -> None:
    sources = re.findall(r"^FROM (\S+)", DOCKERFILE, re.M)
    assert len(sources) == 3
    assert all(re.search(r":[\w.-]+@sha256:[0-9a-f]{64}$", source) for source in sources)


def test_only_listed_folders_can_enter_the_image() -> None:
    assert IGNORE[0] == "*" and "**/.env*" in IGNORE
    allowed = {line[1:] for line in IGNORE if line.startswith("!")}
    assert allowed == {"pyproject.toml", "uv.lock", "alembic.ini", "app", "migrations",
                       "scripts", "content"}
    copied = {name for line in re.findall(r"^COPY (?!--from)(.+)$", DOCKERFILE, re.M)
              for name in line.split()[:-1]}
    assert copied == allowed and all((KB / name).exists() for name in copied)


@pytest.mark.parametrize("name", SERVICES)
def test_every_container_is_locked_down(name: str) -> None:
    service = SERVICES[name]
    assert service["user"] == "10001:10001" and service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert service["mem_limit"] and service["pids_limit"]
    assert not {"privileged", "network_mode", "env_file"} & service.keys()
    assert service["environment"]["APP_ENV"] == "production"
    assert set(service["environment"]) <= {"APP_ENV", "KB_BACKUP_DIR"}  # no secrets in here
    assert all(volume["bind"] == {"create_host_path": False} for volume in service["volumes"])


def test_only_the_api_has_a_port_and_it_is_private_by_default() -> None:
    assert [name for name, service in SERVICES.items() if "ports" in service] == ["kb"]
    assert SERVICES["kb"]["ports"] == ["${KB_BIND_IP:-127.0.0.1}:8100:8100"]
    assert "--workers" not in DOCKERFILE


def test_owner_and_backup_secrets_reach_only_the_jobs_that_need_them() -> None:
    files = {name: mounts(name)["/app/.env"]["source"] for name in SERVICES if name != "models"}
    assert files == {"kb": "../.env", "watch": "../.env", "daily": "../.env",
                     "backup": "../.env.owner", "migrate": "../.env.owner"}
    writable = {(name, target) for name in SERVICES for target, volume in mounts(name).items()
                if not volume.get("read_only")}
    assert writable == {("backup", "/backups"), ("models", "/app/models")}


def test_jobs_never_start_by_themselves_and_run_real_scripts() -> None:
    for name, service in SERVICES.items():
        if name == "kb":
            continue
        if name == "watch":  # runs all the time next to the KB, so it restarts like the KB
            assert "profiles" not in service and service["restart"] == "unless-stopped"
        else:
            assert service["profiles"] == ["jobs"]
        if service["command"][0] == "python":
            assert (KB / service["command"][1]).is_file()
