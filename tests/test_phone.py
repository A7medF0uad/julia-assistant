import unittest
from unittest.mock import patch

import assistant as a
import julia as j
import phone


class Calls(unittest.TestCase):
    def setUp(self):
        self.bot = j.Julia()
        self.speak = patch.object(a, "speak").start()
        self.call = patch.object(phone, "call").start()
        patch.object(phone, "contacts", return_value=[("Omar Ali", "+201000000001"),
                                                     ("Omar Samir", "+201000000002"),
                                                     ("Mona", "+201000000003")]).start()
        self.addCleanup(patch.stopall)

    def test_exact_name_calls(self):
        self.bot.handle("voice", "Julia, call Mona on WhatsApp.")
        self.call.assert_called_once_with("whatsapp", "+201000000003")

    def test_without_name_a_call_is_confirmed_by_name(self):
        self.bot.handle("voice", "call Mona")
        self.bot.handle("voice", "yes")
        self.call.assert_not_called()
        self.bot.handle("voice", "Julia confirm")
        self.call.assert_called_once()

    def test_two_matches_do_not_call(self):
        self.bot.handle("voice", "Julia call Omar on phone")
        self.call.assert_not_called()

    def test_partial_name_needs_confirmation(self):
        self.bot.handle("voice", "Julia call Samir")
        self.call.assert_not_called()
        self.bot.handle("voice", "Julia confirm")
        self.call.assert_called_once_with("phone", "+201000000002")

    def test_contact_output_is_parsed(self):
        patch.stopall()
        patch.object(phone, "VCF", phone.Path("/nonexistent")).start()
        out = "Row: 0 display_name=Ali, Dr, data1=+20 100-000\n"
        with patch.object(phone, "adb", return_value=out):
            self.assertEqual(phone.contacts("phone"), [("Ali, Dr", "+20100000")])


class Bluetooth(unittest.TestCase):
    def test_vcf_with_encoded_name(self):
        card = ("BEGIN:VCARD\nVERSION:2.1\n"
                "FN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:=D8=B9=D9=85=\n=D8=B1=D9=88\n"
                "TEL;CELL:+20 100-000\nEND:VCARD\n")
        self.assertEqual(phone.read_vcf(card), [("عمرو", "+20100000")])

    def test_dials_over_bluetooth_without_adb(self):
        with (
            patch.object(phone, "bluetooth_phone", return_value="/org/pipewire/Telephony/ag0"),
            patch.object(phone, "_busctl", return_value="") as bus,
            patch.object(phone, "adb") as adb,
        ):
            phone.call("phone", "+20100")
        self.assertEqual(bus.call_args.args[-3:], ("Dial", "s", "+20100"))
        adb.assert_not_called()


if __name__ == "__main__":
    unittest.main()
