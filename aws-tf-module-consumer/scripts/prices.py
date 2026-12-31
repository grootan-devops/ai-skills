#!/usr/bin/env python3
"""Today's AWS price of a thing from the public price lists, and the cost level of a fixed price. No AWS login.

    prices.py services <word>                              # which service code; without a match all codes
    prices.py find <code> --region <region> <word> <word>  # rows that have all words
    prices.py level <price>/hx<number> <price>/mo          # one environment: price, /h or /mo, x number

Exit 0: answered. 1: nothing has all words. 2: wrong call, or unknown because the list cannot be read. 3: the list
is big: tell the user, then run again with --big.
"""

import argparse
import csv
import heapq
import http.client
import io
import json
import os
import re
import sys
import tempfile
import time
from datetime import date
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

# The cost levels, lowest first, and here only. A sum has the last level whose number it is above. USD a month.
LEVELS = (
    (0, "low", "Use it."),
    (5, "warning", "Name the price and a cheaper way."),
    (15, "risk", "Only with a real reason. Say the price, and go on only after a yes."),
    (25, "very risky", "Do not suggest it. Only if somebody asks for it and has a special need: warn, and get the OK of DevOps first."),
)
HOURS = 730
BASE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws"
CACHE = Path(os.environ.get("XDG_CACHE_HOME", "~/.cache")).expanduser() / "aws-tf-module-consumer" / "prices"
DAYS = 7
BIG = 50_000_000
# Seconds for one whole download, and for one wait for data.
LIMIT, BIG_LIMIT, WAIT = 120, 900, 60
# Columns that only number a row.
SKIP = {"SKU", "OfferTermCode", "RateCode", "TermType", "EffectiveDate", "PricePerUnit", "PriceDescription", "StartingRange", "EndingRange"}


class Unknown(Exception):
    """The price cannot be read."""


class Big(Exception):
    """A download that the user must hear of first."""


def get(path, method="GET"):
    return urlopen(Request(f"{BASE}/{path}", method=method, headers={"User-Agent": "aws-tf-module-consumer"}), timeout=WAIT)


def lines(response, deadline):
    """The text of a download line by line, and an error when it is too slow or breaks off."""
    read = 0
    for raw in io.BufferedReader(response, 1 << 20):
        read += len(raw)
        if time.monotonic() > deadline:
            raise Unknown("the download took too long")
        yield raw.decode("utf-8", "replace")
    expected = response.headers.get("Content-Length")
    if expected and int(expected) != read:
        raise Unknown("the download broke off")


def write_atomic(target, fill):
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=target.parent, suffix=".part")
    try:
        with open(handle, "w", encoding="utf-8", newline="") as file:
            fill(file)
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def download(path, target, limit):
    """Keep the OnDemand rows of a CSV price list, read as a stream."""

    def fill(file):
        with get(path) as response:
            rows = csv.reader(lines(response, time.monotonic() + limit))
            published, header = "", []
            for row in rows:
                if row and row[0] == "Publication Date":
                    published = row[1][:10]
                if row and row[0] == "SKU":
                    header = row
                    break
            if not {"TermType", "Unit", "PricePerUnit", "PriceDescription"} <= set(header):
                raise Unknown("this is not a price list")
            out = csv.writer(file)
            out.writerow(["#", date.today().isoformat(), published])
            for row in rows:
                cell = dict(zip(header, row))
                # A capacity reservation is not the price of a thing.
                if cell.get("TermType") != "OnDemand" or cell.get("CapacityStatus") not in (None, "", "Used") or "Unused" in cell.get("usageType", ""):
                    continue
                text = " ".join(value for name, value in cell.items() if value and name not in SKIP)
                out.writerow([cell["PricePerUnit"], cell["Unit"], cell.get("StartingRange", ""), cell.get("EndingRange", ""),
                              cell.get("usageType", ""), cell["PriceDescription"], text])

    write_atomic(target, fill)


def cached(target):
    """(date of the download, publication date) of a cached list, or None."""
    try:
        with open(target, encoding="utf-8", newline="") as file:
            mark, fetched, published = next(csv.reader(file))
        return (date.fromisoformat(fetched), published) if mark == "#" else None
    except (OSError, ValueError, StopIteration):
        return None


def source(code, region):
    """The path of the list and its size. A worldwide service has one list for all Regions."""
    path = f"{code}/current/{region}/index.csv"
    try:
        response = get(path, "HEAD")
    except HTTPError as error:
        if error.code != 404:
            raise
        try:
            with get(f"{code}/current/region_index.json") as index:
                regions = set(json.load(index)["regions"])
        except HTTPError:
            raise Unknown(f"no price list has the code {code}: see `services`") from None
        if regions != {"aws-other"}:
            raise Unknown(f"{code} has no price list for {region}") from None
        path = f"{code}/current/index.csv"
        response = get(path, "HEAD")
    with response:
        return path, int(response.headers.get("Content-Length") or 0)


def price_list(code, region, big_ok):
    """(file, date of the download, publication date, note)."""
    if not re.fullmatch(r"[A-Za-z0-9]{2,64}", code):
        raise Unknown("that is no service code: letters and digits only")
    if not re.fullmatch(r"[a-z]{2}(-[a-z]+){1,3}-[0-9]{1,2}", region):
        raise Unknown("that is no Region, such as eu-west-1")
    target = CACHE / f"{code}-{region}.csv"
    old = cached(target)
    if old and (date.today() - old[0]).days < DAYS:
        return (target, *old, "")
    try:
        path, size = source(code, region)
        if size > BIG and not big_ok:
            if old:
                return (target, *old, f"OLD list: run again with --big to read {size // 1_000_000} MB anew.")
            raise Big(f"The price list of {code} in {region} is {size // 1_000_000} MB. Tell the user, then run again with --big.")
        if size > BIG:
            print(f"Reading {size // 1_000_000} MB of {code} in {region}...", file=sys.stderr, flush=True)
        download(path, target, BIG_LIMIT if size > BIG else LIMIT)
    except (OSError, ValueError, http.client.HTTPException, csv.Error, Unknown) as error:
        if old:
            return (target, *old, f"OLD list, a new one cannot be read: {error}")
        raise Unknown(str(error)) from None
    return (target, *cached(target), "")


def plain(number):
    return format(number.normalize(), "f")


def cents(number):
    """Rounded up, so that the level fits the printed number."""
    return number.quantize(Decimal("0.01"), rounding=ROUND_CEILING)


def show(row):
    price, unit, start, end, usage, description, _ = row
    price = Decimal(price)
    text = f"{plain(price)} per {unit}"
    if unit.lower().endswith(("hr", "hrs", "hour", "hours", "hourly")):
        text += f" | {plain(price)}/h = {cents(price * HOURS)} a month"
    elif unit.lower().endswith(("mo", "month", "months")):
        text += f" | {plain(price)}/mo"
    if start not in ("", "0") or end not in ("", "Inf"):
        text += f" | tier from {start} to {end}"
    return f"{text} | {usage} | {description}"


def find(args):
    target, fetched, published, note = price_list(args.code, args.region, args.big)
    words = [word.lower() for word in args.words]
    count = 0

    def matches(rows):
        nonlocal count
        for row in rows:
            if all(word in f"{row[5]} {row[6]}".lower() for word in words):
                count += 1
                yield row

    def order(row):
        return (row[4], row[5], float(row[2]) if row[2].replace(".", "", 1).isdigit() else 0.0)

    with open(target, encoding="utf-8", newline="") as file:
        rows = csv.reader(file)
        next(rows)
        first = heapq.nsmallest(max(args.limit, 1), matches(rows), key=order)
    print(f"{args.code}, {args.region}: list of {published}, read {fetched}. USD, on demand, without tax and discounts.")
    if note:
        print(note)
    for row in first:
        print(show(row))
    if count > len(first):
        print(f"and {count - len(first)} more rows: add a word")
    if not count:
        print("No row has all words. Try fewer words.")
    return 0 if count else 1


def services(args):
    target = CACHE / "services.json"
    note = ""
    try:
        saved = json.loads(target.read_text(encoding="utf-8"))
        age = (date.today() - date.fromisoformat(saved["fetched"])).days
    except (OSError, ValueError, KeyError):
        saved, age = None, None
    if saved is None or age >= DAYS:
        try:
            with get("index.json") as response:
                saved = {"fetched": date.today().isoformat(), "codes": sorted(json.load(response)["offers"])}
            write_atomic(target, lambda file: json.dump(saved, file))
        except (OSError, ValueError, KeyError, http.client.HTTPException) as error:
            if saved is None:
                raise Unknown(str(error)) from None
            note = f"OLD list of {saved['fetched']}, a new one cannot be read: {error}"
    words = [word.lower() for word in args.words]
    found = [code for code in saved["codes"] if all(word in code.lower() for word in words)]
    if note:
        print(note)
    if words and found:
        print("\n".join(found))
        print("Not the right one? `services` without a word shows all codes.")
        return 0
    if words:
        print("No service code has these words.")
    # A part of a service, such as a disk, is in the list of another one. The reader knows which: no table of names here.
    print("All codes. A part of a service is in the list of the service that it belongs to:")
    print(" ".join(saved["codes"]))
    return 1 if words else 0


def level(args):
    total, unknown = Decimal(0), False
    for item in args.prices:
        match = re.fullmatch(r"(?:unknown|(\d+(?:\.\d+)?|\.\d+)/(h|mo))(?:x(\d+(?:\.\d+)?))?", item)
        if not match:
            print(f"{item}: write <price>/h or <price>/mo, with x<number> for more than one, or unknown", file=sys.stderr)
            return 2
        price, per, number = match.groups()
        if price is None:
            unknown = True
            print(f"{item}: not known")
            continue
        month = Decimal(price) * (HOURS if per == "h" else 1) * Decimal(number or 1)
        total += month
        print(f"{item} = {cents(month)} a month")
    total = cents(total)
    above, name, do = LEVELS[-1] if unknown else ([LEVELS[0]] + [entry for entry in LEVELS if total > entry[0]])[-1]
    print(f"sum for one environment: {'unknown, the known part is ' if unknown else ''}{total} USD a month")
    print(f"level: {name}")
    print(f"do: {'Ask DevOps for the price. ' if unknown else ''}{do}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("services", help="service codes that match")
    one.add_argument("words", nargs="*")
    one.set_defaults(run=services)
    one = commands.add_parser("find", help="price rows of one service in one Region that have all words")
    one.add_argument("code")
    one.add_argument("words", nargs="+")
    one.add_argument("--region", required=True)
    one.add_argument("--limit", type=int, default=20)
    one.add_argument("--big", action="store_true", help="the user knows of the big download")
    one.set_defaults(run=find)
    one = commands.add_parser("level", help="sum of one environment, its level and what to do")
    one.add_argument("prices", nargs="+", help="<price>/h or <price>/mo, then x<number>; or unknown")
    one.set_defaults(run=level)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except Big as error:
        print(error, file=sys.stderr)
        return 3
    except Unknown as error:
        print(f"{error}\nThe price is unknown: ask DevOps.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
