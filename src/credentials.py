from __future__ import annotations

import ctypes as ct
import hashlib
import json
from ctypes import wintypes as wt

from i18n import tr
from ssh_core import EffectiveHost


class Credential(ct.Structure):
    _fields_ = [
        ("Flags", wt.DWORD), ("Type", wt.DWORD), ("TargetName", wt.LPWSTR),
        ("Comment", wt.LPWSTR), ("LastWritten", wt.FILETIME), ("CredentialBlobSize", wt.DWORD),
        ("CredentialBlob", ct.POINTER(ct.c_ubyte)), ("Persist", wt.DWORD),
        ("AttributeCount", wt.DWORD), ("Attributes", ct.c_void_p),
        ("TargetAlias", wt.LPWSTR), ("UserName", wt.LPWSTR),
    ]


CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168
MAX_SECRET_BYTES = 2560


def target_name(host):
    return credential_key(host, host.user)


def credential_key(host, user):
    endpoint = json.dumps([host.id, host.address.casefold(), host.port, user], ensure_ascii=True)
    digest = hashlib.sha256(endpoint.encode("ascii")).hexdigest()
    # Kept from the original app name so passwords saved earlier are still found.
    return f"SSHConnectStandalone/profile/{digest}"


def vault_target(host):
    user = host.configured_user if isinstance(host, EffectiveHost) else host.user
    return credential_key(host, user)


class CredentialStore:
    def __init__(self):
        self.api = ct.WinDLL("advapi32", use_last_error=True)
        self.api.CredReadW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.POINTER(ct.POINTER(Credential))]
        self.api.CredReadW.restype = wt.BOOL
        self.api.CredWriteW.argtypes = [ct.POINTER(Credential), wt.DWORD]
        self.api.CredWriteW.restype = wt.BOOL
        self.api.CredDeleteW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
        self.api.CredDeleteW.restype = wt.BOOL
        self.api.CredFree.argtypes = [ct.c_void_p]
        self.api.CredFree.restype = None

    def read(self, host, *, exists_only=False):
        result = self._lookup(host, exists_only=exists_only)
        return result if exists_only or result is None else result[1]

    def record(self, host):
        return self._lookup(host, any_user=True)

    def _lookup(self, host, *, exists_only=False, any_user=False):
        result = ct.POINTER(Credential)()
        if not self.api.CredReadW(vault_target(host), CRED_TYPE_GENERIC, 0, ct.byref(result)):
            code = ct.get_last_error()
            if code == ERROR_NOT_FOUND:
                return False if exists_only else None
            raise ct.WinError(code)
        try:
            user = result.contents.UserName or ""
            if not any_user and user != host.user:
                return False if exists_only else None
            if exists_only:
                return True
            blob = ct.string_at(result.contents.CredentialBlob, result.contents.CredentialBlobSize)
            return user, blob.decode("utf-16-le")
        finally:
            self.api.CredFree(result)

    def save(self, host, password, *, user=None):
        if user is None:
            user = host.user
        data = bytearray(password, "utf-16-le")
        if not 0 < len(data) <= MAX_SECRET_BYTES:
            raise ValueError(tr("Lösenordet är tomt eller för långt för Windows autentiseringshanterare."))
        blob = (ct.c_ubyte * len(data)).from_buffer(data)
        credential = Credential(
            Type=CRED_TYPE_GENERIC, TargetName=vault_target(host),
            Comment=f"SSH Workflow – {host.id}"[:255], CredentialBlobSize=len(data),
            CredentialBlob=blob, Persist=CRED_PERSIST_LOCAL_MACHINE, UserName=user or None,
        )
        try:
            if not self.api.CredWriteW(ct.byref(credential), 0):
                raise ct.WinError(ct.get_last_error())
        finally:
            ct.memset(blob, 0, len(data))

    def remove(self, host):
        if not self.api.CredDeleteW(vault_target(host), CRED_TYPE_GENERIC, 0):
            code = ct.get_last_error()
            if code != ERROR_NOT_FOUND:
                raise ct.WinError(code)
