"""Task: ตรวจ CSV ใน staging ก่อน save -- ไม่ทำให้ task fail: เจอปัญหาแค่ log warning แล้ว pipeline ไปต่อจนจบ
save ใช้การตรวจชุดเดียวกันตัดสินชื่อไฟล์: มีปัญหา -> <ชื่อ>_issue.csv + <ชื่อ>_issue.xlsx (ระบายสีช่องที่มีปัญหา)
- ปัญหาทั้งไฟล์: ไม่มีข้อมูล, คอลัมน์หาย, ดึงจาก API ไม่ได้ (notes ที่ transform เขียนไว้)
- ปัญหารายช่อง: แถวซ้ำ, วันที่ผิดรูปแบบ, พิกัดนอกประเทศไทย, ฝนไม่ใช่ตัวเลข/ติดลบ/สูงผิดปกติ
คืนค่า path เดิม เพื่อส่งต่อให้ task save
"""
import logging
from collections import defaultdict, namedtuple
from datetime import datetime

from . import config, storage

log = logging.getLogger(__name__)
# กรอบประเทศไทยแบบหยาบ ๆ
LAT_RANGE = (5.0, 21.0)
LON_RANGE = (97.0, 106.0)
# mm ต่อวัน มากกว่านี้ถือว่าน่าสงสัย
MAX_RAIN_24H = 500.0

# row = index ใน rows (None = ปัญหาทั้งไฟล์), column = ชื่อคอลัมน์ (None = ทั้งแถว)
Issue = namedtuple("Issue", "row column message")


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _check_structure(rows, header):
    if not rows:
        return [Issue(None, None, "no rows")]
    missing = set(header) - set(rows[0])
    if missing:
        return [Issue(None, None, "missing columns %s" % sorted(missing))]
    return []


def _check_unique(rows, keys):
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        key = tuple(row[k] for k in keys)
        if any(key):   # บางสถานีไม่มี station_id -> ไม่นับว่าซ้ำ
            groups[key].append(i)
    return [Issue(i, keys[0], "duplicate %s = %s" % (keys, list(key)))
            for key, index in groups.items() if len(index) > 1 for i in index]


def _check_dates(rows, column, fmt):
    issues = []
    for i, row in enumerate(rows):
        try:
            datetime.strptime(row[column], fmt)
        except ValueError:
            issues.append(Issue(i, column, "bad %s %r (expected %s)" % (column, row[column], fmt)))
    return issues


def _check_coords(rows):
    issues = []
    for i, row in enumerate(rows):
        if row["lat"] == "" and row["lon"] == "":
            continue   # สถานีที่จับคู่ชื่อไม่ได้ ไม่มีพิกัด (log ไว้แล้วตอน transform)
        for column, (low, high) in (("lat", LAT_RANGE), ("lon", LON_RANGE)):
            value = _to_float(row[column])
            if value is None or not low <= value <= high:
                issues.append(Issue(i, column, "%s %r outside Thailand (%g-%g)" % (column, row[column], low, high)))
    return issues


def _check_rain(rows, column):
    issues = []
    for i, row in enumerate(rows):
        if row[column] == "":
            continue   # ไม่มีค่าฝน = ปกติ
        value = _to_float(row[column])
        if value is None:
            problem = "not a number"
        elif value < 0:
            problem = "negative"
        elif value > MAX_RAIN_24H:
            problem = "more than %gmm" % MAX_RAIN_24H
        else:
            continue
        issues.append(Issue(i, column, "%s %r %s" % (column, row[column], problem)))
    return issues


def notes_to_issues(notes, rows):
    index = {row.get("station_id"): i for i, row in enumerate(rows)}
    return [Issue(index.get(note.get("station_id")) if note.get("station_id") else None, None, note["message"])
            for note in notes]


def find_station_issues(rows):
    issues = _check_structure(rows, config.STATION_HEADER)
    if issues:
        return issues
    return _check_unique(rows, ["station_id"]) + _check_coords(rows)


def find_daily_issues(rows):
    issues = _check_structure(rows, config.DAILY_HEADER)
    if issues:
        return issues
    return (_check_unique(rows, ["station_name_th", "date"]) + _check_dates(rows, "date", "%Y-%m-%d")
            + _check_rain(rows, "rain(mm)"))


def find_today_issues(rows):
    issues = _check_structure(rows, config.TODAY_HEADER)
    if issues:
        return issues
    return (_check_unique(rows, ["station_id"]) + _check_dates(rows, "datetime", "%Y-%m-%d %H:%M:%S")
            + _check_coords(rows) + _check_rain(rows, "rain(mm)"))


def check(csv_path, find_issues):
    """อ่าน CSV staging + notes ของมัน -> (rows, issues) ใช้ทั้งใน validate และ save"""
    rows = storage.read_csv(csv_path)
    return rows, notes_to_issues(storage.read_notes(csv_path), rows) + find_issues(rows)


def _log(csv_path, rows, issues):
    if issues:
        log.warning("%s: %d rows, %d issues (file will be saved as *_issue), e.g. %s",
                    csv_path, len(rows), len(issues), [issue.message for issue in issues[:5]])
    else:
        log.info("%s: %d rows OK", csv_path, len(rows))
    return csv_path


def validate_station(csv_path):
    return _log(csv_path, *check(csv_path, find_station_issues))


def validate_daily(csv_path):
    return _log(csv_path, *check(csv_path, find_daily_issues))


def validate_today(csv_path):
    return _log(csv_path, *check(csv_path, find_today_issues))
