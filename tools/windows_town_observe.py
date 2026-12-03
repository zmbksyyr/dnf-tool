"""Read the same verified original ELF's user map in its owned native Windows host."""
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time

from linux_town_observe import ELF_SHA256, town_users
from runtime_context import file_hash, windows_session


def game_pid(rows):
    matches = [row for row in rows if row.startswith('game ') and '应用已初始化' in row]
    if len(matches) != 1:
        raise ValueError('Expected one initialized original game row')
    match = re.search(r' · PID ([1-9][0-9]*)$', matches[0])
    if not match:
        raise ValueError('Initialized game lacks an unambiguous live PID')
    return int(match.group(1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--uid', required=True, type=int, action='append')
    parser.add_argument('--samples', type=int, default=1)
    parser.add_argument('--interval', type=float, default=.2)
    args = parser.parse_args()
    if not 1 <= len(args.uid) <= 6 or len(set(args.uid)) != len(args.uid) or min(args.uid) <= 0:
        parser.error('Use one to six distinct positive account UIDs')
    if not 1 <= args.samples <= 100 or not .05 <= args.interval <= 1 or args.samples * args.interval > 20:
        parser.error('Use one to 100 samples and at most 20 seconds')
    runtime = windows_session(args.workspace.resolve())
    instance, package = Path(runtime['instance']), Path(runtime['package'])
    executable = instance / 'home/neople/game/df_game_r'
    if file_hash(executable) != ELF_SHA256:
        raise ValueError('Town layout requires the verified original ELF')
    pid = game_pid(runtime['current_service_rows'])
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4)]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    handle = kernel.OpenProcess(0x100000 | 0x1000 | 0x10, False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        image = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(image))
        if not kernel.QueryFullProcessImageNameW(handle, 0, image, ctypes.byref(length)):
            raise ctypes.WinError(ctypes.get_last_error())
        expected = (package / 'resources/dnf-host-x86.exe').resolve()
        if Path(image.value).resolve() != expected:
            raise ValueError('Game PID belongs to a different native host')
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(value) for value in times)):
            raise ctypes.WinError(ctypes.get_last_error())
        creation = times[0].dwLowDateTime | times[0].dwHighDateTime << 32

        def read(address, size):
            if not 0x10000 <= address <= 0xFFFFFFFF - size or not 1 <= size <= 64:
                raise ValueError('Out-of-bounds original-game read')
            buffer = ctypes.create_string_buffer(size)
            count = ctypes.c_size_t()
            if not kernel.ReadProcessMemory(handle, address, buffer, size, ctypes.byref(count)) or count.value != size:
                raise ctypes.WinError(ctypes.get_last_error())
            return buffer.raw

        started = time.monotonic()
        samples = []
        for index in range(args.samples):
            rows = town_users(read, set(args.uid))
            samples.append({'seconds': time.monotonic() - started, 'users': rows})
            if index + 1 < args.samples:
                time.sleep(args.interval)
        if kernel.WaitForSingleObject(handle, 0) != 258:
            raise ValueError('The same original game exited during sampling')
        print(json.dumps({'at': datetime.now(timezone.utc).isoformat(), 'platform': 'windows',
                          'game_pid': pid, 'game_sha256': ELF_SHA256, 'creation_filetime': creation,
                          'host': str(expected), 'host_sha256': file_hash(expected),
                          'requested': sorted(args.uid), 'users': rows, 'samples': samples,
                          'scope': 'Read-only original-ELF users through the owned native host; not movement quality or chat receipt'}))
    finally:
        kernel.CloseHandle(handle)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
