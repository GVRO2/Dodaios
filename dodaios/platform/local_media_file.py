"""Open a validated local media path without following a newly planted link.

The caller validates the path and its workspace boundary first. This module
closes the replacement window during the final open by refusing every reparse
component while holding its parent directory open.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import BinaryIO


def open_local_media_file(path: Path) -> BinaryIO:
    """Return an opened regular file, refusing links in all path components."""
    if os.name == "nt":
        return _open_windows(path)
    return _open_posix(path)


def _open_posix(path: Path) -> BinaryIO:
    if not path.is_absolute() or not path.name:
        raise OSError("media path must be absolute")
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    file_flags = os.O_RDONLY | os.O_NOFOLLOW
    directory = os.open(path.anchor, directory_flags)
    try:
        for part in path.parts[1:-1]:
            following = os.open(part, directory_flags, dir_fd=directory)
            os.close(directory)
            directory = following
        descriptor = os.open(path.name, file_flags, dir_fd=directory)
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise OSError("media target is not a regular file")
            return os.fdopen(descriptor, "rb")
        except BaseException:  # broad-except: close the descriptor on every failure
            os.close(descriptor)
            raise
    finally:
        os.close(directory)


def _open_windows(path: Path) -> BinaryIO:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    from dodaios.platform.open_path import _is_share_path, _on_network_drive

    if not path.is_absolute() or not path.name or not path.drive:
        raise OSError("media path must be on a local drive")
    if _is_share_path(path) or _on_network_drive(path):
        raise OSError("media path must not use a network drive")

    class _FileInfo(ctypes.Structure):
        _fields_ = [
            ("dwFileAttributes", wintypes.DWORD),
            ("ftCreationTime", wintypes.FILETIME),
            ("ftLastAccessTime", wintypes.FILETIME),
            ("ftLastWriteTime", wintypes.FILETIME),
            ("dwVolumeSerialNumber", wintypes.DWORD),
            ("nFileSizeHigh", wintypes.DWORD),
            ("nFileSizeLow", wintypes.DWORD),
            ("nNumberOfLinks", wintypes.DWORD),
            ("nFileIndexHigh", wintypes.DWORD),
            ("nFileIndexLow", wintypes.DWORD),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.GetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.POINTER(_FileInfo)]
    kernel.GetFileInformationByHandle.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL

    read_attributes = 0x80
    generic_read = 0x80000000
    share_read = 0x1  # Deny WRITE and DELETE on held directories, including reparse updates.
    open_existing = 3
    no_reparse = 0x00200000
    open_directory = 0x02000000
    reparse_attribute = 0x400
    directory_attribute = 0x10
    invalid = ctypes.c_void_p(-1).value
    held: list[int] = []
    final_handle: int | None = None
    try:
        segments = [Path(path.anchor)]
        for part in path.parts[1:]:
            segments.append(segments[-1] / part)
        for index, component in enumerate(segments):
            final = index == len(segments) - 1
            access = generic_read if final else read_attributes
            handle = kernel.CreateFileW(
                str(component), access, share_read, None,
                open_existing, no_reparse | open_directory, None,
            )
            if handle == invalid or handle is None:
                raise OSError(ctypes.get_last_error(), "cannot open local media component")
            held.append(handle)
            info = _FileInfo()
            if not kernel.GetFileInformationByHandle(handle, ctypes.byref(info)):
                raise OSError(ctypes.get_last_error(), "cannot inspect local media component")
            if info.dwFileAttributes & reparse_attribute:
                raise OSError("local media component is a reparse point")
            is_directory = bool(info.dwFileAttributes & directory_attribute)
            if is_directory == final:
                raise OSError("local media component has the wrong type")
        final_handle = held.pop()
        descriptor = msvcrt.open_osfhandle(final_handle, os.O_RDONLY | os.O_BINARY)
        final_handle = None  # The Python descriptor now owns the native handle.
        try:
            return os.fdopen(descriptor, "rb")
        except BaseException:  # broad-except: close the descriptor on every failure
            os.close(descriptor)
            raise
    finally:
        if final_handle is not None:
            kernel.CloseHandle(final_handle)
        for handle in reversed(held):
            kernel.CloseHandle(handle)
