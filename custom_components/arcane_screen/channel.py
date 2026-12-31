"""PiPup Service notification channel on the tested Hikvision Android 10 build."""
from __future__ import annotations

import re
import struct
from collections.abc import Awaitable, Callable

from .const import PIPUP_PACKAGE

# INotificationManager transaction numbers are private and build-specific.
FINGERPRINT = "DS-KH9XXX/DS-KH9XXX/VIS:10/QD4A.200805.003/44740:userdebug/release-keys"
ADB = Callable[..., Awaitable[list[str]]]


class ChannelError(Exception):
    """The channel cannot be safely read or changed."""


def _string(value: str) -> bytes:
    """Android Parcel String16 with terminator and four-byte alignment."""
    data = value.encode("utf-16le")
    return struct.pack("<i", len(data) // 2) + data + bytes(4 - len(data) % 4)


# Successful reply containing one inline NotificationChannel. Each of the
# channel ID, name and description has a presence flag before its string.
_PRESENT = struct.pack("<i", 1)
_HEADER = struct.pack("<iii", 0, 1, 1) + _string("android.app.NotificationChannel")
_PREFIX = _HEADER + _PRESENT + b"".join(
    _PRESENT + _string(value) for value in ("service_channel", "Service", "Service")
)


def _parse(reply: str) -> bytes:
    """Decode service call's hex dump, rejecting exceptions and unfamiliar layouts."""
    data = bytearray()
    for offset, row in re.findall(r"^\s*0x([\da-f]{8}): ((?:[\da-f]{8} +){1,4})'", reply, re.M):
        if int(offset, 16) != len(data):
            raise ChannelError("Incomplete PiPup notification channel reply")
        for word in row.split():
            data.extend(struct.pack("<I", int(word, 16)))
    # The two observed sound URI encodings have different sizes.
    if not data.startswith(_PREFIX) or len(data) not in (368, 400):
        raise ChannelError("PiPup Service channel missing or unsupported Android reply")
    if not 0 <= struct.unpack_from("<i", data, len(_PREFIX))[0] <= 5:
        raise ChannelError("Invalid PiPup notification importance")
    return bytes(data)


async def service_notifications(adb: ADB, enabled: bool | None = None) -> bool:
    """Read, optionally change, and verify only PiPup's Service importance."""
    build, package = await adb(
        "getprop ro.build.fingerprint", f"pm list packages -U {PIPUP_PACKAGE}"
    )
    if build != FINGERPRINT:
        raise ChannelError("PiPup Service notification control is unsupported on this firmware")
    match = re.fullmatch(rf"package:{re.escape(PIPUP_PACKAGE)} uid:([0-9]+)", package)
    if not match:
        raise ChannelError("Cannot determine PiPup's Android UID")
    target = f"s16 {PIPUP_PACKAGE} i32 {match[1]}"
    read = f"service call notification 36 {target} i32 0"
    (reply,) = await adb(read)
    current = _parse(reply)
    importance = len(_PREFIX)
    if enabled is None or bool(current[importance]) == enabled:
        return bool(current[importance])

    updated = bytearray(current)
    updated[importance] = 3 if enabled else 0
    # Reuse the inline presence flag and original channel, including sound,
    # vibration and user settings. Binder's i32 arguments are signed.
    args = " ".join(
        f"i32 {word}" for (word,) in struct.iter_unpack("<i", updated[len(_HEADER):])
    )
    result, reply = await adb(f"service call notification 31 {target} {args}", read)
    if not result.startswith("Result: Parcel(00000000 ") or _parse(reply)[importance] != updated[importance]:
        raise ChannelError("Android did not confirm the PiPup Service notification change")
    return enabled
