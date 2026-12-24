"""Windows 当前用户凭据。非 Windows 环境通过 DEEPSEEK_API_KEY 注入。"""
import ctypes as ct
import os
from ctypes import wintypes as win

TARGET = "qa-brain/DeepSeek"
GENERIC = 1


class Credential(ct.Structure):
    _fields_ = [
        ("Flags", win.DWORD), ("Type", win.DWORD), ("TargetName", win.LPWSTR),
        ("Comment", win.LPWSTR), ("LastWritten", win.FILETIME),
        ("CredentialBlobSize", win.DWORD), ("CredentialBlob", ct.c_void_p),
        ("Persist", win.DWORD), ("AttributeCount", win.DWORD),
        ("Attributes", ct.c_void_p), ("TargetAlias", win.LPWSTR), ("UserName", win.LPWSTR),
    ]


def local_key() -> str:
    if os.name != "nt":
        return ""
    api = ct.WinDLL("Advapi32", use_last_error=True)
    entry = ct.POINTER(Credential)()
    if not api.CredReadW(ct.c_wchar_p(TARGET), GENERIC, 0, ct.byref(entry)):
        if ct.get_last_error() in (1168, 1312):
            return ""
        raise OSError("Windows Credential Manager unavailable")
    try:
        record = entry.contents
        return ct.string_at(record.CredentialBlob, record.CredentialBlobSize).decode("utf8")
    finally:
        api.CredFree(entry)


def save_key(value: str):
    if os.name != "nt":
        raise OSError("Use DEEPSEEK_API_KEY on this platform")
    api = ct.WinDLL("Advapi32", use_last_error=True)
    buf = ct.create_string_buffer(value.encode("utf8"))
    credential = Credential(Type=GENERIC, TargetName=TARGET, UserName="qa-brain",
                            CredentialBlob=ct.addressof(buf), CredentialBlobSize=len(buf.raw)-1,
                            Persist=2)
    if not api.CredWriteW(ct.byref(credential), 0):
        raise OSError("Cannot save the local credential")
    if local_key() != value:
        raise OSError("Credential verification failed")
