"""Minimize credentials inherited by bridge-managed child processes."""

from __future__ import annotations

import os
from collections.abc import Mapping, MutableMapping


SENSITIVE_ENV_SUFFIXES = (
    "_API_KEY",
    "_TOKEN",
    "_SECRET",
    "_PASSWORD",
    "_CREDENTIAL",
    "_CREDENTIALS",
    "_PRIVATE_KEY",
    "_ACCESS_KEY",
)

SENSITIVE_ENV_NAMES = {
    "OPENAI_ADMIN_KEY",
    "AWS_ACCESS_KEY_ID",
    "AWS_SESSION_TOKEN",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "DOCKER_AUTH_CONFIG",
    "KUBECONFIG",
    "SSH_AUTH_SOCK",
}


def is_sensitive_environment_name(name: str) -> bool:
    """Identify environment variables that can grant access to external accounts."""
    normalized = name.upper()
    return (
        normalized in SENSITIVE_ENV_NAMES
        or normalized.endswith(SENSITIVE_ENV_SUFFIXES)
    )


def remove_sensitive_environment_variables(
    environment: MutableMapping[str, str],
) -> None:
    """Remove secret-bearing variables from a mutable child-process environment."""
    for name in tuple(environment):
        if is_sensitive_environment_name(name):
            environment.pop(name, None)


def sanitized_environment(
    source: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Copy an environment while excluding variables that carry credentials."""
    environment = dict(os.environ if source is None else source)
    remove_sensitive_environment_variables(environment)
    return environment
