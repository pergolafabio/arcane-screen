"""Exercise the Android channel transport without a connected screen."""
import unittest
from unittest.mock import AsyncMock

from custom_components.arcane_screen.channel import ChannelError, FINGERPRINT, service_notifications


# Android 10 getNotificationChannelsForPackage response with Service disabled.
WORDS = """
00000000 00000001 00000001 0000001f 006e0061 00720064 0069006f 002e0064 00700061 002e0070
006f004e 00690074 00690066 00610063 00690074 006e006f 00680043 006e0061 0065006e 0000006c
00000001 00000001 0000000f 00650073 00760072 00630069 005f0065 00680063 006e0061 0065006e
0000006c 00000001 00000007 00650053 00760072 00630069 00000065 00000001 00000007 00650053
00760072 00630069 00000065 00000000 00000000 fffffc18 00000001 00000001 0000002c 006f0063
0074006e 006e0065 003a0074 002f002f 00650073 00740074 006e0069 00730067 0073002f 00730079
00650074 002f006d 006f006e 00690074 00690066 00610063 00690074 006e006f 0073005f 0075006f
0064006e 00000000 00000000 ffffffff 00000004 00000001 00000000 00000001 00000000 00000000
00000001 00000005 00000004 ffffffff 00000800 00000000 00000000 fffff847 00000000 00000000
00000001 00000000
""".split()
INFO = [FINGERPRINT, "package:nl.rogro82.pipup uid:10052"]


def reply(words):
    rows = [
        f"  0x{i * 4:08x}: {' '.join(words[i:i + 4])} '................'"
        for i in range(0, len(words), 4)
    ]
    return "Result: Parcel(\n" + "\n".join(rows) + ")"


class ChannelTests(unittest.IsolatedAsyncioTestCase):
    async def test_preserve_channel(self):
        for enabled in (True, False):
            before, after = WORDS.copy(), WORDS.copy()
            before[43] = "00000000" if enabled else "00000003"
            after[43] = "00000003" if enabled else "00000000"
            adb = AsyncMock(side_effect=[INFO, [reply(before)], ["Result: Parcel(00000000    '....')", reply(after)]])
            self.assertIs(await service_notifications(adb, enabled), enabled)
            write, verify = adb.await_args.args
            self.assertEqual(verify, "service call notification 36 s16 nl.rogro82.pipup i32 10052 i32 0")
            self.assertTrue(write.startswith("service call notification 31 s16 nl.rogro82.pipup i32 10052 "))
            self.assertEqual([f"{int(w) & 0xffffffff:08x}" for w in write.split()[9::2]], after[20:])

    async def test_read_and_idempotent_disable(self):
        for requested in (None, False):
            adb = AsyncMock(side_effect=[INFO, [reply(WORDS)]])
            self.assertIs(await service_notifications(adb, requested), False)
            self.assertEqual(adb.await_count, 2)

    async def test_reject_unsafe_writes(self):
        for info, data in [
            (["other firmware", INFO[1]], reply(WORDS)),
            ([FINGERPRINT, ""], reply(WORDS)),
            (INFO, reply(WORDS[:-1])),
            (INFO, reply(WORDS).replace("00650073", "00000000")),
            (INFO, "Permission denied"),
        ]:
            adb = AsyncMock(side_effect=[info, [data]])
            with self.assertRaises(ChannelError):
                await service_notifications(adb, True)
            self.assertLessEqual(adb.await_count, 2)

    async def test_failed_readback(self):
        adb = AsyncMock(side_effect=[INFO, [reply(WORDS)], ["Result: Parcel(00000000    '....')", reply(WORDS)]])
        with self.assertRaises(ChannelError):
            await service_notifications(adb, True)
