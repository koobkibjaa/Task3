"""Task: ดึงฝนรายวันของทุกสถานีใน 1 เดือน จาก API rain_monthly_graph แล้วเก็บ JSON ดิบ

API นี้ต้องเรียกทีละสถานี -> ~4,000 request ต่อเดือน ใช้เวลานาน
ฝนรายวัน = ฝนสะสม 07:00 ของวันนั้น ถึง 07:00 ของวันถัดไป
"""
import logging

from . import api, config, storage

log = logging.getLogger(__name__)


def fetch_daily(year, month, station_ids=None):
    if station_ids is None:
        station_ids = [row["station_id"] for row in storage.read_csv(config.STATION_FILE)]

    result = {}
    failed = []
    for i, station_id in enumerate(station_ids, 1):
        params = {"station_id": station_id, "month": month, "year": year}
        # สถานีไหนดึงไม่ได้ -> เก็บ {"error": ...} แล้วไปสถานีถัดไป (transform บันทึกเป็นปัญหาของสถานีนั้น)
        result[station_id] = api.get_json_safe(config.DAILY_API, params=params)
        if "error" in result[station_id]:
            failed.append(station_id)
        if i % 200 == 0:
            log.info("%d/%d stations", i, len(station_ids))

    path = config.RAW_DIR / "daily" / ("%d-%02d.json" % (year, month))
    storage.write_json(path, result)
    if failed:
        log.warning("%d/%d stations failed, e.g. %s", len(failed), len(station_ids), failed[:10])
    log.info("fetched %d stations -> %s", len(result) - len(failed), path)
    return str(path)
