"""
chay_nen.py
Viec tu dong chay cung trang web, tren MOT luong nen (khong bao gio hai viec chong nhau):
  - doc may chu (mac dinh moi 30 phut) -> dung lai bo du lieu -> co ngay moi thi hoc lai
  - ghep so do that vao cac du bao da phat hanh
  - thu du bao thoi tiet moi 3 gio
Du bao theo lich chay o luong rieng, xem lich_du_bao.py.
Khong viec nao loi ma lam dung trang web; loi duoc ghi lai va hien o muc Du lieu may chu.
"""

import threading
import time
from collections import deque
from datetime import datetime

import cau_hinh as CH
import doc_may_chu as MC
import hoc_lai_dinh_ky as HL
import kho_du_bao as KHO
import lam_sach_du_lieu as LS
import lich_du_bao as LICH
import thu_thap_du_bao as TT

NHAT_KY = deque(maxlen=300)
TT_NEN = {"dang_lam": None, "doc_cuoi": None, "doc_loi": None, "doc_ke_tiep": None,
          "so_db": None, "thoi_tiet_cuoi": None, "thoi_tiet_loi": None}
_goi = threading.Event()
_tep_log = CH.GOC / "data" / "nhat_ky.txt"


def log(s=""):
    d = f"[{datetime.now():%d/%m %H:%M:%S}] {s}"
    NHAT_KY.append(d)
    print(d, flush=True)
    try:
        _tep_log.parent.mkdir(parents=True, exist_ok=True)
        if _tep_log.exists() and _tep_log.stat().st_size > 5_000_000:
            _tep_log.replace(_tep_log.with_suffix(".cu.txt"))
        with open(_tep_log, "a", encoding="utf-8") as f:
            f.write(d + "\n")
    except OSError:
        pass


def doc_va_hoc():
    TT_NEN["dang_lam"] = "Đang đọc máy chủ"
    try:
        kq = MC.doc_phan_moi(log)
        TT_NEN.update(doc_cuoi=datetime.now().isoformat(timespec="seconds"), so_db=kq["so_db"],
                      doc_loi="; ".join(f"{k}: {v}" for k, v in list(kq["loi"].items())[:3]) or None)
        doi = bool(kq["doc_duoc"])
    except Exception as e:                       # noqa: BLE001
        TT_NEN["doc_loi"] = f"Không kết nối được máy chủ {CH.MC['dia_chi']}: {str(e)[:250]}"
        log(f"KHONG ket noi duoc may chu: {str(e)[:250]}")
        doi = False
    # Van xet bo du lieu va hoc lai ca khi mat ket noi: lan truoc co the da doc xong ma chua kip hoc.
    if doi or (not LS.BO_SACH.exists() and any(MC.THU_MUC_1P.glob("ETArc*.parquet"))):
        TT_NEN["dang_lam"] = "Đang dựng bộ dữ liệu"
        LS.chay()
    n = KHO.ghep_thuc_te()
    if n:
        log(f"Ghep so do that vao {n:,} diem da du bao")
    TT_NEN["dang_lam"] = "Đang học lại"
    HL.hoc_lai(log=log)


def thu_thoi_tiet():
    TT_NEN["dang_lam"] = "Đang lấy dự báo thời tiết"
    with TT.KHOA:
        ok = TT.mot_lan(CH.GOC / "data" / "du_bao")
    TT_NEN["thoi_tiet_loi"] = None if ok else "Không gọi được Open-Meteo. Kiểm tra máy có vào được internet không."
    if ok:
        TT_NEN["thoi_tiet_cuoi"] = datetime.now().isoformat(timespec="seconds")


def _vong():
    moi = max(5, int(CH.MC.get("doc_lai_sau_phut", 30))) * 60
    ke_doc = ke_tt = 0.0
    (CH.GOC / "data" / "du_bao").mkdir(parents=True, exist_ok=True)
    while True:
        bam_tay = _goi.is_set()
        _goi.clear()
        for den_han, viec, ten in ((bam_tay or time.time() >= ke_doc, doc_va_hoc, "doc may chu"),
                                   (time.time() >= ke_tt, thu_thoi_tiet, "thu thoi tiet")):
            if not den_han:
                continue
            try:
                viec()
            except Exception as e:               # noqa: BLE001
                log(f"LOI khi {ten}: {e}")
                if viec is doc_va_hoc:
                    TT_NEN["doc_loi"] = f"Lỗi khi xử lý dữ liệu: {str(e)[:250]}"
            if viec is doc_va_hoc:
                ke_doc = time.time() + moi
            else:
                ke_tt = time.time() + (3 * 3600 if not TT_NEN["thoi_tiet_loi"] else 1800)
        TT_NEN["dang_lam"] = None
        TT_NEN["doc_ke_tiep"] = datetime.fromtimestamp(ke_doc).isoformat(timespec="seconds")
        _goi.wait(timeout=max(5, min(ke_doc, ke_tt) - time.time()))


def bat_dau(phat_hanh_4h):
    TT.SO_LAN_THU_LAI, TT.CHO_GIUA_HAI_LAN = 2, 3
    threading.Thread(target=_vong, daemon=True, name="chay-nen").start()
    LICH.bat_dau(phat_hanh_4h, log)


def doc_ngay():
    _goi.set()


def trang_thai():
    return {**TT_NEN, "may_chu": CH.MC["dia_chi"], "cac_ngay": MC.xem_so(),
            "hoc_lai": HL.doc_trang_thai(),
            "lich_ke_tiep": LICH.ke_tiep(), "lich": KHO.lich_gan_day(), "nhat_ky": list(NHAT_KY)[-60:]}
