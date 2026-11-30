"""HTTP client ที่ใช้ร่วมกันทุก fetch task: retry อัตโนมัติเมื่อ server error / timeout"""
import logging

import requests
import truststore
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import config

log = logging.getLogger(__name__)
_session = None


def get_session():
    global _session
    if _session is None:
        # www.tmd.go.th ส่ง certificate มาไม่ครบ (ขาด intermediate CA ของ GlobalSign)
        #-> SSLError: CERTIFICATE_VERIFY_FAILED; truststore ให้ Python ตรวจ cert ผ่าน OS (เหมือน browser)
        #(ยังตรวจ SSL ตามปกติ ไม่ใช่การปิดด้วย verify=False)
        truststore.inject_into_ssl()
        retry = Retry(total=3, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504], allowed_methods=["GET"])
        _session = requests.Session()
        _session.mount("https://", HTTPAdapter(max_retries=retry))
    return _session


def get_json(url, params=None):
    response = get_session().get(url, params=params, timeout=config.TIMEOUT)
    response.raise_for_status()
    return response.json()


def get_json_safe(url, params=None):
    """เหมือน get_json แต่ไม่ raise: ดึงไม่ได้ (หลัง retry แล้ว) -> คืน {"error": ...} ให้ pipeline ทำงานต่อจนจบ"""
    try:
        return get_json(url, params)
    except (requests.RequestException, ValueError) as e:
        log.warning("GET %s %s failed: %s", url, params or "", e)
        return {"error": "%s: %s" % (type(e).__name__, e)}
