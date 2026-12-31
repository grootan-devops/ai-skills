"""Checks for the prices and the cost levels. No network: a fake price list takes the place of AWS."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import prices  # noqa: E402

HEADER = ["SKU", "TermType", "PriceDescription", "StartingRange", "EndingRange", "Unit", "PricePerUnit", "usageType", "Instance Type",
          "CapacityStatus"]
ROWS = [
    ["a", "OnDemand", "per NAT Gateway Hour", "0", "Inf", "Hrs", "0.0500000000", "EU-NatGateway-Hours", "", ""],
    ["b", "OnDemand", "per GB, first tier", "0", "10", "GB", "0.1000000000", "EU-Bytes", "", ""],
    ["c", "OnDemand", "per GB, next tier", "10", "Inf", "GB", "0.0800000000", "EU-Bytes", "", ""],
    ["d", "OnDemand", "per GB-month of disk", "0", "Inf", "GB-Mo", "0.0900000000", "EU-Disk", "", ""],
    ["e", "Reserved", "reserved NAT Gateway Hour", "0", "Inf", "Hrs", "0.0100000000", "EU-NatGateway-Reserved", "", ""],
    ["f", "OnDemand", "unused reservation", "0", "Inf", "Hrs", "9", "EU-UnusedBox:t9.big", "t9.big", "UnusedCapacityReservation"],
    ["g", "OnDemand", "per On Demand Linux t9.big Instance Hour", "0", "Inf", "Hrs", "0.0200000000", "EU-BoxUsage:t9.big", "t9.big", "Used"],
]


def price_csv(rows=ROWS):
    head = ['"FormatVersion","v1.0"', '"Disclaimer","x"', '"Publication Date","2026-01-02T00:00:00Z"', '"Version","1"', '"OfferCode","x"']
    table = [",".join(f'"{cell}"' for cell in row) for row in [HEADER, *rows]]
    return ("\n".join(head + table) + "\n").encode()


class Response(io.BytesIO):
    def __init__(self, body, length=None):
        super().__init__(body)
        self.headers = {"Content-Length": str(len(body) if length is None else length)}


class Aws:
    """Answers by path. A missing path is a 404, `down` is no network."""

    def __init__(self):
        self.files, self.lengths, self.calls, self.down = {}, {}, [], False

    def __call__(self, request, timeout):
        path = request.full_url[len(prices.BASE) + 1:]
        self.calls.append((request.get_method(), path))
        if self.down:
            raise URLError("no network")
        if path not in self.files:
            raise HTTPError(request.full_url, 404, "no", {}, None)
        return Response(self.files[path], self.lengths.get(path))


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cache = Path(temp.name) / "prices"
        self.aws = Aws()
        self.path = "AmazonX/current/eu-west-1/index.csv"
        self.aws.files[self.path] = price_csv()
        for name, value in (("CACHE", self.cache), ("urlopen", self.aws)):
            patcher = patch.object(prices, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_script(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = prices.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def find(self, *words, code="AmazonX", region="eu-west-1"):
        return self.run_script("find", code, "--region", region, *words)

    def age(self, days):
        target = self.cache / "AmazonX-eu-west-1.csv"
        text = target.read_text(encoding="utf-8")
        target.write_text(text.replace(date.today().isoformat(), (date.today() - timedelta(days=days)).isoformat(), 1), encoding="utf-8")


class Find(Case):
    def test_hourly_price_has_the_month(self):
        code, out, _ = self.find("nat", "GATEWAY")
        self.assertEqual(code, 0)
        self.assertIn("0.05 per Hrs | 0.05/h = 36.50 a month | EU-NatGateway-Hours", out)
        self.assertNotIn("Reserved", out)

    def test_tiers_show_their_range_in_order(self):
        _, out, _ = self.find("tier")
        self.assertLess(out.index("tier from 0 to 10"), out.index("tier from 10 to Inf"))

    def test_price_by_month_and_capacity_reservations_left_out(self):
        self.assertIn("0.09/mo", self.find("disk")[1])
        _, out, _ = self.find("t9.big")
        self.assertIn("0.02/h = 14.60 a month", out)
        self.assertNotIn("unused", out)

    def test_limit_says_how_many_more(self):
        _, out, _ = self.run_script("find", "AmazonX", "--region", "eu-west-1", "--limit", "1", "per")
        self.assertIn("and 4 more rows", out)

    def test_no_row(self):
        code, out, _ = self.find("nothing")
        self.assertEqual(code, 1)
        self.assertIn("No row has all words", out)

    def test_bad_region_or_code_never_leaves_the_computer(self):
        for code, region in (("../x", "eu-west-1"), ("AmazonX?a=1", "eu-west-1"), ("AmazonX", "../.."), ("AmazonX", "eu-west-1/x"),
                             ("AmazonX", "eu-west-1\n"), ("AmazonX\n", "eu-west-1"), ("a.b.example", "eu-west-1")):
            with self.subTest(code=code, region=region):
                status, _, err = self.find("x", code=code, region=region)
                self.assertEqual(status, 2)
                self.assertIn("ask DevOps", err)
        self.assertEqual(self.aws.calls, [])

    def test_unknown_code_and_region_without_list(self):
        self.assertIn("see `services`", self.find("x", code="Nope")[2])
        self.aws.files["AmazonX/current/region_index.json"] = json.dumps({"regions": {"eu-west-1": {}}}).encode()
        self.assertIn("no price list for eu-west-9", self.find("x", region="eu-west-9")[2])

    def test_worldwide_service(self):
        self.aws.files["World/current/region_index.json"] = json.dumps({"regions": {"aws-other": {}}}).encode()
        self.aws.files["World/current/index.csv"] = price_csv()
        self.assertEqual(self.find("disk", code="World")[0], 0)


class Cache(Case):
    def test_fresh_list_is_read_once(self):
        self.find("disk")
        self.aws.calls.clear()
        self.age(6)
        self.assertEqual(self.find("disk")[0], 0)
        self.assertEqual(self.aws.calls, [])

    def test_week_old_list_is_read_again(self):
        self.find("disk")
        self.age(7)
        self.aws.calls.clear()
        _, out, _ = self.find("disk")
        self.assertIn(("GET", self.path), self.aws.calls)
        self.assertNotIn("OLD", out)

    def test_old_list_with_its_date_when_there_is_no_network(self):
        self.find("disk")
        self.age(30)
        self.aws.down = True
        code, out, _ = self.find("disk")
        self.assertEqual(code, 0)
        self.assertIn(f"read {date.today() - timedelta(days=30)}", out)
        self.assertIn("OLD list", out)

    def test_no_network_and_no_list_is_unknown(self):
        self.aws.down = True
        code, out, err = self.find("disk")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("unknown: ask DevOps", err)

    def test_broken_download_leaves_nothing(self):
        self.aws.lengths[self.path] = len(price_csv()) + 10
        code, _, err = self.find("disk")
        self.assertEqual(code, 2)
        self.assertIn("broke off", err)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_broken_download_keeps_the_old_list(self):
        self.find("disk")
        self.age(30)
        before = (self.cache / "AmazonX-eu-west-1.csv").read_bytes()
        self.aws.lengths[self.path] = len(price_csv()) + 10
        self.assertIn("OLD list", self.find("disk")[1])
        self.assertEqual([file.read_bytes() for file in self.cache.iterdir()], [before])

    def test_too_slow_and_not_a_price_list(self):
        with patch.object(prices, "LIMIT", -1):
            self.assertIn("took too long", self.find("disk")[2])
        self.aws.files[self.path] = b"<html>sorry</html>\n"
        self.assertIn("not a price list", self.find("disk")[2])

    def test_big_list_only_after_the_user_knows(self):
        with patch.object(prices, "BIG", 10):
            code, _, err = self.find("disk")
            self.assertEqual(code, 3)
            self.assertIn("Tell the user", err)
            self.assertNotIn(("GET", self.path), self.aws.calls)
            code, _, err = self.run_script("find", "AmazonX", "--region", "eu-west-1", "--big", "disk")
            self.assertEqual(code, 0)
            self.assertIn("Reading", err)
            self.age(30)
            self.assertIn("run again with --big", self.find("disk")[1])


class Services(Case):
    def setUp(self):
        super().setUp()
        self.aws.files["index.json"] = json.dumps({"offers": {"AmazonEC2": {}, "AmazonEKS": {}, "AWSELB": {}}}).encode()

    def test_words_find_a_code(self):
        code, out, _ = self.run_script("services", "eks")
        self.assertEqual((code, out.splitlines()[0]), (0, "AmazonEKS"))
        self.assertNotIn("AmazonEC2", out)

    def test_without_a_match_all_codes_are_shown(self):
        code, out, _ = self.run_script("services", "disk")
        self.assertEqual(code, 1)
        self.assertIn("AWSELB AmazonEC2 AmazonEKS", out)
        code, out, _ = self.run_script("services")
        self.assertEqual(code, 0)
        self.assertIn("AWSELB AmazonEC2 AmazonEKS", out)

    def test_no_network(self):
        self.aws.down = True
        self.assertEqual(self.run_script("services", "eks")[0], 2)


class Level(Case):
    def level(self, *items):
        code, out, _ = self.run_script("level", *items)
        self.assertEqual(code, 0)
        return out.split("level: ")[1].split("\n")[0]

    def test_thresholds_are_still_the_lower_level(self):
        for amount, name in (("0", "low"), ("5", "low"), ("5.001", "warning"), ("15", "warning"), ("15.01", "risk"), ("25", "risk"),
                             ("25.01", "very risky")):
            with self.subTest(amount=amount):
                self.assertEqual(self.level(f"{amount}/mo"), name)

    def test_hours_numbers_and_the_sum(self):
        _, out, _ = self.run_script("level", "0.01/h", "2.5/mox3")
        self.assertIn("0.01/h = 7.30 a month", out)
        self.assertIn("sum for one environment: 14.80 USD a month", out)
        self.assertIn(prices.LEVELS[1][2], out)

    def test_several_of_a_low_one_are_higher(self):
        self.assertEqual(self.level("4/mo"), "low")
        self.assertEqual(self.level("4/mox4"), "risk")

    def test_unknown_is_the_highest(self):
        _, out, _ = self.run_script("level", "1/mo", "unknownx2")
        self.assertIn("level: very risky", out)
        self.assertIn("Ask DevOps", out)

    def test_a_price_without_h_or_mo_is_refused(self):
        for item in ("12", "12/y", "1e3/mo", "nan/mo", "12/mo x2", "$12/mo"):
            with self.subTest(item=item):
                code, out, err = self.run_script("level", item)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("/h or <price>/mo", err)


if __name__ == "__main__":
    unittest.main()
