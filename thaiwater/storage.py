"""อ่าน/เขียนไฟล์ JSON และ CSV
ทุกฟังก์ชันเขียนทับไฟล์เดิม (ไม่ append) และเขียนลงไฟล์ .tmp ก่อนแล้วค่อย rename
"""
import csv
import json
import logging
import math
import os
import shutil
from pathlib import Path

from . import config

log = logging.getLogger(__name__)


def _tmp(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path.with_name(path.name + ".tmp")


def write_json(path, data):
    tmp = _tmp(path)
    with open(tmp, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False)
    os.replace(tmp, path)


def read_json(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def write_csv(path, header, rows):
    # บางสถานีมีตัวอักษรที่ tis-620 เขียนไม่ได้ (ภาษาลาว, non-breaking space) -> errors="replace" ให้เป็น '?'
    tmp = _tmp(path)
    with open(tmp, "w", encoding=config.ENCODING, errors="replace", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)
    os.replace(tmp, path)


def read_csv(path):
    with open(path, encoding=config.ENCODING, newline="") as file:
        return list(csv.DictReader(file))


def copy_file(src, dst):
    tmp = _tmp(dst)
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)


def _notes_path(csv_path):
    return Path(str(csv_path) + ".notes.json")


def write_notes(csv_path, notes):
    """ปัญหาที่ transform เจอแต่ไม่อยู่ใน CSV (เช่นดึงจาก API ไม่ได้): [{"station_id": .. หรือ None, "message": ..}]"""
    write_json(_notes_path(csv_path), notes)


def read_notes(csv_path):
    path = _notes_path(csv_path)
    return read_json(path) if path.exists() else []


def _excel_value(column, value):
    # ตัวเลขให้เป็นตัวเลขใน Excel ยกเว้นรหัสสถานี
    if column.endswith("_id"):
        return value
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    return number if math.isfinite(number) else value


def write_xlsx(path, header, rows, issues):
    """Excel ของไฟล์ที่มีปัญหา: sheet issues = รายการปัญหาทั้งหมด, sheet data = ข้อมูล
    ช่องที่มีปัญหาสีแดง / ปัญหาทั้งแถวสีเหลือง (ชี้เมาส์ที่ช่องเพื่อดูสาเหตุ)
    rows = list ของ dict, issues = list ของ validate.Issue
    """
    try:
        from openpyxl import Workbook
        from openpyxl.comments import Comment
        from openpyxl.styles import Font, PatternFill
    except ImportError:
        log.warning("openpyxl not installed -> skip %s (pip install openpyxl)", path)
        return None

    red = PatternFill("solid", fgColor="FFC7CE")
    yellow = PatternFill("solid", fgColor="FFEB9C")
    col_no = {col: n for n, col in enumerate(header, 1)}

    wb = Workbook()
    summary = wb.active
    summary.title = "issues"
    summary.append(["excel_row", "station_id", "column", "message"])
    data = wb.create_sheet("data")
    data.append(header)
    for row in rows:
        data.append([_excel_value(col, row.get(col, "")) for col in header])
    for sheet in (summary, data):
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        sheet.freeze_panes = "A2"

    comments = {}
    # ระบายทั้งแถวก่อน แล้วค่อยระบายรายช่อง -> สีแดงไม่โดนสีเหลืองทับ
    for issue in sorted(issues, key=lambda i: i.column in col_no):
        if issue.row is None:
            summary.append(["", "", "", issue.message])
            continue
        excel_row = issue.row + 2
        summary.append([excel_row, rows[issue.row].get("station_id", ""), issue.column or "", issue.message])
        if issue.column in col_no:
            data.cell(excel_row, col_no[issue.column]).fill = red
            comments.setdefault((excel_row, col_no[issue.column]), []).append(issue.message)
        else:
            for n in col_no.values():
                data.cell(excel_row, n).fill = yellow
            comments.setdefault((excel_row, 1), []).append(issue.message)
    for (r, c), messages in comments.items():
        data.cell(r, c).comment = Comment("\n".join(messages), "pipeline")

    tmp = _tmp(path)
    wb.save(tmp)
    os.replace(tmp, path)
    return str(path)
