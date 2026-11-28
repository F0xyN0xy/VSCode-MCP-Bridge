"""Windows Credential Manager access for the runtime API key.

The secret is never written to the bridge JSON configuration or a profile.
Only the manager process reads it and passes it to child processes through
CONTROL_PLANE_API_KEY in their environment.
"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

CREDENTIAL_TARGET = "VSCodeMCPBridge/CONTROL_PLANE_API_KEY"
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


class _CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", _FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


def _wincred():
    if os.name != "nt":
        raise RuntimeError("Windows Credential Manager is available only on Windows.")
    return ctypes.WinDLL("Advapi32.dll", use_last_error=True)


def store_runtime_key(secret: str) -> None:
    if not isinstance(secret, str) or not secret.strip():
        raise ValueError("Runtime API key cannot be empty.")

    encoded = secret.encode("utf-16-le")
    if len(encoded) > 2560:
        raise ValueError("Runtime API key is longer than Windows Credential Manager allows.")

    buffer = ctypes.create_string_buffer(encoded)
    credential = _CREDENTIALW()
    credential.Flags = 0
    credential.Type = CRED_TYPE_GENERIC
    credential.TargetName = CREDENTIAL_TARGET
    credential.Comment = "VS Code MCP Bridge runtime credential"
    credential.CredentialBlobSize = len(encoded)
    credential.CredentialBlob = ctypes.cast(
        buffer, ctypes.POINTER(ctypes.c_ubyte)
    )
    credential.Persist = CRED_PERSIST_LOCAL_MACHINE
    credential.AttributeCount = 0
    credential.Attributes = None
    credential.TargetAlias = None
    credential.UserName = "CONTROL_PLANE_API_KEY"

    api = _wincred()
    api.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIALW), wintypes.DWORD]
    api.CredWriteW.restype = wintypes.BOOL
    if not api.CredWriteW(ctypes.byref(credential), 0):
        error = ctypes.get_last_error()
        raise OSError(error, "Windows Credential Manager could not save the runtime key.")


def has_runtime_key() -> bool:
    """Check whether a runtime key exists without exposing its value."""
    api = _wincred()
    credential_pointer = ctypes.POINTER(_CREDENTIALW)()
    api.CredReadW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_CREDENTIALW)),
    ]
    api.CredReadW.restype = wintypes.BOOL
    if not api.CredReadW(CREDENTIAL_TARGET, CRED_TYPE_GENERIC, 0, ctypes.byref(credential_pointer)):
        error = ctypes.get_last_error()
        if error == 1168:
            return False
        raise OSError(error, "Windows Credential Manager could not check the runtime key.")
    api.CredFree.argtypes = [ctypes.c_void_p]
    api.CredFree.restype = None
    api.CredFree(credential_pointer)
    return True


def read_runtime_key() -> str | None:
    api = _wincred()
    credential_pointer = ctypes.POINTER(_CREDENTIALW)()
    api.CredReadW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_CREDENTIALW)),
    ]
    api.CredReadW.restype = wintypes.BOOL

    if not api.CredReadW(
        CREDENTIAL_TARGET,
        CRED_TYPE_GENERIC,
        0,
        ctypes.byref(credential_pointer),
    ):
        error = ctypes.get_last_error()
        if error == 1168:  # ERROR_NOT_FOUND
            return None
        raise OSError(error, "Windows Credential Manager could not read the runtime key.")

    try:
        credential = credential_pointer.contents
        raw = ctypes.string_at(
            credential.CredentialBlob, credential.CredentialBlobSize
        )
        return raw.decode("utf-16-le")
    finally:
        api.CredFree.argtypes = [ctypes.c_void_p]
        api.CredFree.restype = None
        api.CredFree(credential_pointer)


def delete_runtime_key() -> None:
    api = _wincred()
    api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    api.CredDeleteW.restype = wintypes.BOOL
    if not api.CredDeleteW(CREDENTIAL_TARGET, CRED_TYPE_GENERIC, 0):
        error = ctypes.get_last_error()
        if error != 1168:
            raise OSError(error, "Windows Credential Manager could not delete the runtime key.")
