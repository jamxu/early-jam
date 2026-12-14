import io
import unittest
import zipfile

from gapcheck.whoisds import extract_domains, nrd_url


def make_zip(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("domain-names.txt", text)
    return buf.getvalue()


class TestWhoisds(unittest.TestCase):
    def test_url_encodes_zip_name_in_base64(self):
        self.assertEqual(nrd_url("2026-11-23"),
                         "https://www.whoisds.com//whois-database/newly-registered-domains/MjAyNi0xMS0yMy56aXA=/nrd")

    def test_extract_normalizes_lines(self):
        self.assertEqual(extract_domains(make_zip("A.com\r\n\nb.shop \n")), ["a.com", "b.shop"])

    def test_extract_rejects_unexpected_archive(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("other.txt", "a.com")
        with self.assertRaises(KeyError):
            extract_domains(buf.getvalue())


if __name__ == "__main__":
    unittest.main()
