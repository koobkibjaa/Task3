"""Task: เขียน CSV ที่ผ่าน validate แล้วจาก staging เป็นไฟล์ผลลัพธ์
มีปัญหา (ดู validate.py) -> <ชื่อ>_issue.csv + <ชื่อ>_issue.xlsx ระบายสีช่องที่มีปัญหา
ไม่มีปัญหา -> ชื่อปกติ แล้วลบไฟล์ _issue ของวันเดียวกันจากรอบก่อนทิ้ง (รอบใหม่ได้ข้อมูลครบแล้ว)
"""
import logging
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from . import config, storage, validate

log = logging.getLogger(__name__)


def _publish(clean, header, rows, issues):
    flagged = config.issue_path(clean)
    if not rows and (clean.exists() or flagged.exists()):
        # รอบนี้ไม่ได้ข้อมูลเลย (เช่น API ล่ม) -> ไม่เขียนทับไฟล์เดิมที่มีข้อมูลอยู่แล้ว
        log.warning("no rows, keep existing file for %s: %s", clean.name, [issue.message for issue in issues[:5]])
        return None
    out = flagged if issues else clean
    storage.write_csv(out, header, ([row.get(col, "") for col in header] for row in rows))
    for stale in [clean] if issues else [flagged, flagged.with_suffix(".xlsx")]:
        stale.unlink(missing_ok=True)
    if issues:
        storage.write_xlsx(out.with_suffix(".xlsx"), header, rows, issues)
        log.warning("saved %s with %d issues", out, len(issues))
    else:
        log.info("saved %s", out)
    return str(out)


def save_station(csv_path):
    # รายชื่อสถานีเป็นไฟล์อ้างอิง ชื่อคงที่: ถ้าไฟล์ใหม่เสียทั้งไฟล์ ใช้ไฟล์เดิมต่อ
    rows, issues = validate.check(csv_path, validate.find_station_issues)
    if any(issue.row is None for issue in issues) and config.STATION_FILE.exists():
        log.warning("%s: %s -> keep existing %s", csv_path, [issue.message for issue in issues], config.STATION_FILE)
        return str(config.STATION_FILE)
    storage.copy_file(csv_path, config.STATION_FILE)
    log.info("saved %s", config.STATION_FILE)
    return str(config.STATION_FILE)


def save_daily(csv_path):
    # staging ไฟล์เดียวทั้งเดือน -> แยกเป็นไฟล์รายวัน อัปเดตทับไฟล์เดิมของวันนั้นตามสถานี (มีแล้วทับ ยังไม่มีเพิ่ม)
    notes = storage.read_notes(csv_path)
    by_date = defaultdict(dict)   # date -> {station_id: row}
    for row in storage.read_csv(csv_path):
        by_date[row["date"]][row["station_id"]] = row

    paths = []
    for day, new_rows in sorted(by_date.items()):
        clean = config.output_path(config.DAILY_DIR, "interval", date.fromisoformat(day))
        rows = {}
        for old in (clean, config.issue_path(clean)):
            if old.exists():
                rows = {r["station_id"]: r for r in storage.read_csv(old)}
                break
        rows.update(new_rows)
        rows = list(rows.values())
        issues = validate.notes_to_issues(notes, rows) + validate.find_daily_issues(rows)
        paths.append(_publish(clean, config.DAILY_HEADER, rows, issues))
    if not by_date and notes:
        log.warning("%s: no rows to save: %s", csv_path, [note["message"] for note in notes[:5]])
    log.info("saved %d daily files to %s", len(paths), config.DAILY_DIR)
    return paths


def save_today(csv_path):
    # staging ชื่อ rain_24h_<YYYY-MM-DD_HHMM>.csv -> ผลลัพธ์ 1 ไฟล์ต่อวัน รันซ้ำวันเดียวกันเขียนทับ (JSON ดิบใน data/raw ยังเก็บทุกรอบ)
    day = datetime.strptime(Path(csv_path).stem, "rain_24h_%Y-%m-%d_%H%M").date()
    rows, issues = validate.check(csv_path, validate.find_today_issues)
    return _publish(config.output_path(config.TODAY_DIR, "now", day), config.TODAY_HEADER, rows, issues)
