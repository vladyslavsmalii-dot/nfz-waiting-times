# -*- coding: utf-8 -*-
"""
Waiting times for specialists in Poland: download of NFZ open data (API Terminy Leczenia, v1.4).

Usage:
    python nfz.py test       - quick check: is NFZ responding and how many records it holds
    python nfz.py download   - download everything into one table

If the download is interrupted, run it again on the same day:
the parts that were already saved are skipped.

Data source: Narodowy Fundusz Zdrowia, https://api.nfz.gov.pl/
"""

import csv
import gzip
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

# ---------- Settings ----------

# Specialties to download, named as in the NFZ dictionary.
# Cardiology is missing on purpose: NFZ does not publish outpatient cardiology in this dataset.
SPECIALTIES = [
    "PORADNIA ALERGOLOGICZNA",
    "PORADNIA DERMATOLOGICZNA",
    "ŚWIADCZENIA Z ZAKRESU DIABETOLOGII",
    "ŚWIADCZENIA Z ZAKRESU ENDOKRYNOLOGII",
    "ŚWIADCZENIA Z ZAKRESU GASTROENTEROLOGII",
    "ŚWIADCZENIA Z ZAKRESU GRUŹLICY I CHORÓB PŁUC",   # pulmonology
    "ŚWIADCZENIA Z ZAKRESU NEUROLOGII",
    "ŚWIADCZENIA Z ZAKRESU OKULISTYKI",
    "ŚWIADCZENIA Z ZAKRESU ORTOPEDII",
    "ŚWIADCZENIA Z ZAKRESU OTOLARYNGOLOGII",
    "PORADNIA REUMATOLOGICZNA",
    "ŚWIADCZENIA Z ZAKRESU UROLOGII",
]

CASES = {1: "stabilny", 2: "pilny"}   # 1 = stable case, 2 = urgent case

PROVINCES = {
    "01": "dolnośląskie", "02": "kujawsko-pomorskie", "03": "lubelskie",
    "04": "lubuskie", "05": "łódzkie", "06": "małopolskie",
    "07": "mazowieckie", "08": "opolskie", "09": "podkarpackie",
    "10": "podlaskie", "11": "pomorskie", "12": "śląskie",
    "13": "świętokrzyskie", "14": "warmińsko-mazurskie",
    "15": "wielkopolskie", "16": "zachodniopomorskie",
}

PAUSE = 0.5        # seconds between requests, to go easy on the NFZ server
PAGE_SIZE = 25     # NFZ returns at most 25 records per request

# ---------- Implementation ----------

BASE_URL = os.environ.get("NFZ_BASE_URL", "https://apinfz.nfz.gov.pl/app-itl-api-pcus")
FOLDER = Path(__file__).resolve().parent
RETRY_WAIT = [5, 15, 30, 60]   # seconds to wait before each retry

COLUMNS = [
    "snapshot_date", "province_code", "province", "case_type", "benefit",
    "for_children", "provider_code", "provider", "place", "address",
    "locality", "county", "teryt_place", "awaiting", "removed",
    "average_days", "stat_month", "pcus", "pcus_applicable",
    "situation_date", "in_central_registration", "many_places",
    "latitude", "longitude", "queue_id",
]


class NfzError(Exception):
    """NFZ did not respond or returned an error."""


def ask(path, **params):
    """Send one request to NFZ and return the answer as a dictionary."""
    params.update({"format": "json", "api-version": "1.4"})
    url = f"{BASE_URL}/{path}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={
        "User-Agent": "nfz-waiting-times (educational portfolio project)",
        "Accept": "application/json",
    })
    problem = ""
    for wait in RETRY_WAIT + [None]:
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                answer = json.loads(response.read().decode("utf-8"))
            if answer.get("meta", {}).get("count") is None:
                raise NfzError(f"unexpected answer: {str(answer)[:300]}")
            return answer
        except urllib.error.HTTPError as error:
            text = error.read().decode("utf-8", errors="replace")[:300]
            if error.code == 404 and '"errors"' in text:      # nothing found
                return {"meta": {"count": 0}, "data": []}
            problem = f"HTTP {error.code}: {text}"
            if error.code not in (429, 500, 502, 503, 504):   # retrying will not help
                break
        except (OSError, ValueError) as error:                # no connection or a dropped one
            problem = f"no connection: {error}"
        if wait is not None:
            print(f"    NFZ did not respond ({problem[:80]}), retrying in {wait} s")
            time.sleep(wait)
    raise NfzError(problem)


def short_name(name):
    """Short specialty name for the console output."""
    return name.replace("ŚWIADCZENIA Z ZAKRESU ", "").replace("PORADNIA ", "").lower()


def pages_for(count):
    """Number of 25-record pages needed to read count records."""
    return max(1, -(-count // PAGE_SIZE))


# ---------- test mode ----------

def test():
    print("Checking the connection to NFZ...\n")
    print(f"{'Specialty':<48}{'stable':>9}{'urgent':>9}")
    total_pages = 0
    missing = []
    for name in SPECIALTIES:
        counts = []
        for case in CASES:
            answer = ask("queues", case=case, benefit=name, page=1, limit=PAGE_SIZE)
            counts.append(answer["meta"]["count"])
            time.sleep(PAUSE)
        print(f"{name:<48}{counts[0]:>9}{counts[1]:>9}")
        if sum(counts) == 0:
            missing.append(name)
        # queues are downloaded per voivodeship (16), which adds some pages
        total_pages += sum(pages_for(c) + 8 for c in counts)

    print("\nSample record (ophthalmology, Wielkopolska):")
    answer = ask("queues", case=1, benefit="OKULISTYKI", province="15", page=1, limit=PAGE_SIZE)
    if answer["data"]:
        # pick a record with people waiting: it is more telling
        rows = [make_row(r, "15", 1) for r in answer["data"]]
        row = max(rows, key=lambda r: r["awaiting"] or 0)
        for column in ["benefit", "provider", "locality", "awaiting",
                       "average_days", "pcus", "stat_month"]:
            print(f"    {column:<14}{row[column]}")

    minutes = total_pages * (PAUSE + 0.4) / 60
    print(f"\nRequests for a full download: about {total_pages}, roughly {minutes:.0f} min.")
    if missing:
        print("WARNING, nothing found for: " + "; ".join(missing))
    print("CHECK PASSED" if not missing else "Check passed only in part")


# ---------- download mode ----------

def download_part(name, case, province):
    """All queues for one specialty, one case type and one voivodeship."""
    records = {}
    expected = 0
    for _ in range(3):                      # up to three attempts to get every record
        page, last = 1, 1
        while page <= last:
            answer = ask("queues", case=case, benefit=name, province=province,
                         page=page, limit=PAGE_SIZE)
            if page == 1:
                expected = answer["meta"]["count"]
                last = pages_for(expected)
            for record in answer["data"]:
                records[record["id"]] = record
            page += 1
            time.sleep(PAUSE)
        if len(records) >= expected:
            return list(records.values()), expected, True
    return list(records.values()), expected, False


def make_row(record, province, case):
    """Flatten one nested NFZ record into a table row."""
    a = record["attributes"]
    stats = (a.get("statistics") or {}).get("provider-data") or {}
    dates = a.get("dates") or {}
    row = {
        "snapshot_date": date.today().isoformat(),
        "province_code": province,
        "province": PROVINCES[province],
        "case_type": CASES[case],
        "benefit": a.get("benefit"),
        "for_children": a.get("benefits-for-children"),
        "provider_code": a.get("provider-code"),
        "provider": a.get("provider"),
        "place": a.get("place"),
        "address": a.get("address"),
        "locality": a.get("locality"),
        "county": a.get("county"),
        "teryt_place": a.get("teryt-place"),
        "awaiting": stats.get("awaiting"),
        "removed": stats.get("removed"),
        "average_days": stats.get("average-period"),
        "stat_month": stats.get("update"),
        "pcus": dates.get("pcus"),
        "pcus_applicable": dates.get("applicable"),
        "situation_date": dates.get("date-situation-as-at"),
        "in_central_registration": a.get("queue-in-cer"),
        "many_places": a.get("many-places"),
        "latitude": a.get("latitude"),
        "longitude": a.get("longitude"),
        "queue_id": record["id"],
    }
    # some names contain extra spaces and line breaks: collapse them
    return {k: " ".join(v.split()) if isinstance(v, str) else v for k, v in row.items()}


def download():
    today = date.today().isoformat()
    raw = FOLDER / "raw" / today
    raw.mkdir(parents=True, exist_ok=True)

    parts = [(i, name, case, prov) for i, name in enumerate(SPECIALTIES)
             for case in CASES for prov in PROVINCES]
    rows, incomplete = {}, []
    started = time.time()
    done_now = 0

    for number, (i, name, case, prov) in enumerate(parts, start=1):
        short = short_name(name)
        file = raw / f"{i:02d}_{case}_{prov}.json.gz"
        label = f"[{number}/{len(parts)}] {short}, {CASES[case]}, {PROVINCES[prov]}"
        saved = None
        if file.exists():
            try:
                with gzip.open(file, "rt", encoding="utf-8") as f:
                    saved = json.load(f)
                if saved["name"] != name:       # the list of specialties has changed
                    saved = None
            except (OSError, ValueError, EOFError, KeyError):
                saved = None                    # damaged file: download it again
        if saved is None:
            records, expected, complete = download_part(name, case, prov)
            saved = {"name": name, "expected": expected, "records": records}
            if complete:
                temp = raw / f"{file.name}.{os.getpid()}.tmp"
                with gzip.open(temp, "wt", encoding="utf-8") as f:
                    json.dump(saved, f, ensure_ascii=False)
                temp.replace(file)
            else:
                incomplete.append(f"{label}: {len(records)} of {expected}")
            done_now += 1
            left = (time.time() - started) / done_now * (len(parts) - number) / 60
            print(f"{label}: {len(records)} records, about {left:.0f} min left")
        for record in saved["records"]:
            rows[record["id"]] = make_row(record, prov, case)

    table = FOLDER / f"queues_{today}.csv"
    with open(table, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows.values())

    print(f"\nDONE. Rows in the table: {len(rows)}")
    print(f"File: {table}\n")
    print(f"{'Specialty':<32}{'rows':>8}{'no statistics':>17}")
    for name in SPECIALTIES:
        found = [r for r in rows.values() if name in (r["benefit"] or "")]
        empty = sum(r["awaiting"] is None for r in found)
        print(f"{short_name(name):<32}{len(found):>8}{empty:>17}")
    if incomplete:
        print(f"Incomplete parts ({len(incomplete)}), run download again:")
        for line in incomplete:
            print("   ", line)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        if mode == "test":
            test()
        elif mode == "download":
            download()
        else:
            print("Choose a mode: python nfz.py test  or  python nfz.py download")
    except NfzError as error:
        print(f"\nERROR. NFZ did not return the data: {error}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nStopped. The parts already downloaded are saved.")
        sys.exit(1)
