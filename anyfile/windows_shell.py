"""通过已有的 Windows Explorer Shell COM 打开目录。

不创建 explorer.exe / PowerShell 子进程；适合进程被限制、但桌面
Shell 仍然存在的情况。失败时返回 False，由调用方反馈真实错误。
"""

from __future__ import annotations

import ctypes
import logging
import uuid
from ctypes import wintypes
from pathlib import Path

logger = logging.getLogger(__name__)

_CLSID_SHELL_APPLICATION = "{13709620-C279-11CE-A49E-444553540000}"
_IID_IDISPATCH = "{00020400-0000-0000-C000-000000000046}"
_DISPATCH_METHOD = 1


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def __init__(self, value: str):
        super().__init__()
        parsed = uuid.UUID(value)
        self.Data1 = parsed.time_low
        self.Data2 = parsed.time_mid
        self.Data3 = parsed.time_hi_version
        for index, byte in enumerate(parsed.bytes[8:]):
            self.Data4[index] = byte


class _VARIANT_UNION(ctypes.Union):
    _fields_ = [
        ("llVal", ctypes.c_longlong),
        ("bstrVal", ctypes.c_void_p),
        ("punkVal", ctypes.c_void_p),
        ("pdispVal", ctypes.c_void_p),
        ("byref", ctypes.c_void_p),
        ("padding", ctypes.c_byte * 16),
    ]


class _VARIANT(ctypes.Structure):
    _anonymous_ = ("value",)
    _fields_ = [
        ("vt", wintypes.USHORT),
        ("r1", wintypes.USHORT),
        ("r2", wintypes.USHORT),
        ("r3", wintypes.USHORT),
        ("value", _VARIANT_UNION),
    ]


class _DISPPARAMS(ctypes.Structure):
    _fields_ = [
        ("rgvarg", ctypes.POINTER(_VARIANT)),
        ("rgdispidNamedArgs", ctypes.POINTER(ctypes.c_long)),
        ("cArgs", wintypes.UINT),
        ("cNamedArgs", wintypes.UINT),
    ]


class _EXCEPINFO(ctypes.Structure):
    _fields_ = [
        ("wCode", wintypes.WORD),
        ("wReserved", wintypes.WORD),
        ("bstrSource", ctypes.c_void_p),
        ("bstrDescription", ctypes.c_void_p),
        ("bstrHelpFile", ctypes.c_void_p),
        ("dwHelpContext", wintypes.DWORD),
        ("pvReserved", ctypes.c_void_p),
        ("pfnDeferredFillIn", ctypes.c_void_p),
        ("scode", ctypes.c_long),
    ]


def _get_ids_of_names(dispatch, name: str) -> int:
    vtable = ctypes.cast(
        dispatch, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
    )[0]
    get_ids = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.UINT,
        ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_long),
    )(vtable[5])
    oleaut = ctypes.windll.oleaut32
    oleaut.SysAllocString.argtypes = [wintypes.LPCWSTR]
    oleaut.SysAllocString.restype = ctypes.c_void_p
    name_ptr = oleaut.SysAllocString(name)
    names = (ctypes.c_void_p * 1)(name_ptr)
    disp_id = ctypes.c_long()
    iid_null = _GUID("{00000000-0000-0000-0000-000000000000}")
    try:
        result = get_ids(
            dispatch,
            ctypes.byref(iid_null),
            names,
            1,
            0,
            ctypes.byref(disp_id),
        )
    finally:
        oleaut.SysFreeString(name_ptr)
    if result != 0:
        logger.warning("Shell COM GetIDsOfNames(%s) 失败：0x%08X", name, result & 0xFFFFFFFF)
        return -1
    return int(disp_id.value)


def _invoke_explore(dispatch, disp_id: int, folder: Path) -> int:
    vtable = ctypes.cast(
        dispatch, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
    )[0]
    oleaut = ctypes.windll.oleaut32
    oleaut.SysAllocString.argtypes = [wintypes.LPCWSTR]
    oleaut.SysAllocString.restype = ctypes.c_void_p
    folder_ptr = oleaut.SysAllocString(str(folder))
    if not folder_ptr:
        return -2147024882  # E_OUTOFMEMORY
    variant = _VARIANT()
    variant.vt = 8  # VT_BSTR
    variant.bstrVal = folder_ptr
    params = _DISPPARAMS()
    params.rgvarg = ctypes.pointer(variant)
    params.cArgs = 1
    params.cNamedArgs = 0
    invoke = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.c_ulong,
        wintypes.USHORT,
        ctypes.POINTER(_DISPPARAMS),
        ctypes.c_void_p,
        ctypes.POINTER(_EXCEPINFO),
        ctypes.c_void_p,
    )(vtable[6])
    exception = _EXCEPINFO()
    iid_null = _GUID("{00000000-0000-0000-0000-000000000000}")
    try:
        return int(
            invoke(
                dispatch,
                disp_id,
                ctypes.byref(iid_null),
                0,
                _DISPATCH_METHOD,
                ctypes.byref(params),
                None,
                ctypes.byref(exception),
                None,
            )
        )
    finally:
        oleaut.SysFreeString(folder_ptr)


def open_folder_with_shell(folder: Path) -> bool:
    """让已有 Explorer 打开目录；失败不抛异常。"""
    if not folder.is_dir():
        return False
    ole32 = ctypes.windll.ole32
    initialized = ole32.CoInitialize(None)
    if initialized < 0:
        logger.warning("Shell COM CoInitialize 失败：0x%08X", initialized & 0xFFFFFFFF)
        return False
    dispatch = ctypes.c_void_p()
    clsid = _GUID(_CLSID_SHELL_APPLICATION)
    iid = _GUID(_IID_IDISPATCH)
    try:
        create = ole32.CoCreateInstance
        create.argtypes = [
            ctypes.POINTER(_GUID),
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        create.restype = ctypes.c_long
        hr = create(
            ctypes.byref(clsid),
            None,
            4,  # CLSCTX_LOCAL_SERVER
            ctypes.byref(iid),
            ctypes.byref(dispatch),
        )
        if hr != 0 or not dispatch.value:
            logger.warning("Shell.Application 不可用：0x%08X", hr & 0xFFFFFFFF)
            return False
        disp_id = _get_ids_of_names(dispatch, "Explore")
        if disp_id < 0:
            return False
        result = _invoke_explore(dispatch, disp_id, folder)
        if result != 0:
            logger.warning("Shell.Application.Explore 失败：0x%08X %s", result & 0xFFFFFFFF, folder)
            return False
        logger.info("Shell.Application.Explore 成功：%s", folder)
        return True
    except Exception:  # noqa: BLE001
        logger.exception("Shell COM 打开目录异常：%s", folder)
        return False
    finally:
        if dispatch.value:
            try:
                vtable = ctypes.cast(
                    dispatch, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
                )[0]
                release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(
                    vtable[2]
                )
                release(dispatch)
            except Exception:  # noqa: BLE001
                pass
        try:
            ole32.CoUninitialize()
        except Exception:  # noqa: BLE001
            pass

