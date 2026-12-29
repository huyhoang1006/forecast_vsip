"""
cau_hinh.py
Doc cau hinh nha may. Moi tep khac lay toa do, cong suat, may chu TU DAY, khong ghi cung.

    cau_hinh.json          cau hinh chung, co tren git
    cau_hinh_rieng.json    neu co: de len cau hinh chung, CHI o may nay (khong len git)

Khong bao gio ghi mat khau vao hai tep nay.
"""

import json
from datetime import datetime
from pathlib import Path

GOC = Path(__file__).resolve().parent.parent


def _tron(a, b):
    for k, v in b.items():
        a[k] = _tron(a[k], v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
    return a


def doc():
    c = json.loads((GOC / "cau_hinh.json").read_text(encoding="utf-8"))
    rieng = GOC / "cau_hinh_rieng.json"
    return _tron(c, json.loads(rieng.read_text(encoding="utf-8"))) if rieng.exists() else c


C = doc()
NM, MC, DD = C["nha_may"], C["may_chu"], C["diem_do"]
TEN, MA = NM["ten"], NM["ma"]
LAT, LON = float(NM["vi_do"]), float(NM["kinh_do"])
CAP_AC, CAP_DC = float(NM["cong_suat_ac_mw"]), float(NM["cong_suat_dc_mwp"])


def canh_bao():
    """Nhung thong so con TAM, de hien tren trang web cho toi khi duoc xac nhan."""
    ra = []
    if not NM.get("toa_do_da_xac_nhan"):
        ra.append(f"Tọa độ nhà máy ({LAT}, {LON}) là vị trí GẦN ĐÚNG của khu công nghiệp VSIP III, chưa được xác nhận.")
    if not NM.get("cong_suat_da_xac_nhan"):
        ra.append(f"Công suất lắp đặt ({CAP_AC:g} MW) là số TẠM, ước lượng từ công suất lớn nhất đã đo. "
                  "Các chỉ số tính theo phần trăm công suất lắp đặt sẽ đổi khi có số đúng.")
    if datetime.now().astimezone().utcoffset().total_seconds() != 7 * 3600:
        ra.append("Đồng hồ máy này không đặt theo múi giờ Việt Nam. Hãy đổi múi giờ của Windows sang UTC+7, "
                  "nếu không giờ dự báo sẽ lệch.")
    return ra
