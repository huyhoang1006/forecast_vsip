"""
lich_du_bao.py
Tu chay du bao theo lich, KHONG can ai mo trang web (FR-09). Gio trong lich la gio Viet Nam.

    FC-01  moi 30 phut           FC-02, FC-03  2 lan moi ngay           FC-04  1 lan moi tuan

Moi luot co mot khoa rieng nen khong bao gio chay trung. Luot loi duoc thu lai toi da 3 lan, cach
nhau 5 phut. May tat qua gio hen thi luc bat lai chay bu, neu chua qua muon.

Dung mo hinh DA PHE DUYET cho FC-02. Chua phe duyet mo hinh nao thi dung mo hinh moi nhat va ghi
ro la CHAY THU NGHIEM.
"""

import threading
import time

import pandas as pd

import cau_hinh as CH
import du_bao_tuong_lai as DB
import kho_du_bao as KHO
import lam_sach_du_lieu as LS
import quan_ly_van_hanh as QV

MAC_DINH = {"FC-01_moi_phut": 30, "FC-02_gio": ["05:30", "17:00"], "FC-03_gio": ["05:30", "17:00"],
            "FC-04_thu": 2, "FC-04_gio": "05:30"}
LICH = {**MAC_DINH, **CH.C.get("lich_du_bao", {})}
SO_LAN_THU, CHO_THU_LAI = 3, pd.Timedelta(minutes=5)
# tre hon muc nay thi khong chay bu nua
TRE_TOI_DA = {"FC-01": pd.Timedelta(minutes=20), "FC-02": pd.Timedelta(hours=6),
              "FC-03": pd.Timedelta(hours=6), "FC-04": pd.Timedelta(days=6)}


def bay_gio_vn():
    return pd.Timestamp.now("UTC").tz_localize(None) + KHO.VN


def cac_moc(cn, t):
    """Cac moc theo lich trong khoang mot tuan truoc va sau t, tang dan."""
    ngay = [t.normalize() + pd.Timedelta(days=i) for i in range(-7, 8)]
    if cn == "FC-01":
        b = f"{int(LICH['FC-01_moi_phut'])}min"
        return [t.floor(b), t.floor(b) + pd.Timedelta(b)]
    if cn == "FC-04":                      # thu 2 = 2, ..., thu 7 = 7, chu nhat = 8
        return [d + pd.Timedelta(LICH["FC-04_gio"] + ":00") for d in ngay if d.weekday() + 2 == int(LICH["FC-04_thu"])]
    return sorted(d + pd.Timedelta(g + ":00") for d in ngay for g in LICH[cn + "_gio"])


def chon_mo_hinh():
    mid = QV.dang_dung("FC-02")
    if mid:
        return mid
    uv = QV.ung_vien("FC-02")
    return uv[0]["model_id"] if uv else None


def chay_mot_luot(cn, moc, phat_hanh_4h, log):
    khoa = f"lich|{cn}|{moc:%Y-%m-%dT%H:%M}"
    cu = KHO.lich_cu(khoa)
    nay = bay_gio_vn()
    if cu:
        if cu["trang_thai"] in ("THANH_CONG", "BO_QUA") or cu["so_lan_thu"] >= SO_LAN_THU:
            return
        if nay - pd.Timestamp(cu["bat_dau"]) < CHO_THU_LAI:
            return
    lan = (cu["so_lan_thu"] if cu else 0) + 1
    mid = chon_mo_hinh()
    if not mid or not LS.BO_SACH.exists():
        return                              # chua co mo hinh/so lieu: cho, khong tinh la mot lan loi
    KHO.lich_ghi(khoa, cn, moc, "DANG_CHAY", lan, nay)
    try:
        if cn == "FC-01":
            phat_hanh_4h(mid, "tu_dong")
        else:
            so_ngay, buoc = DB.CHUC_NANG_FC[cn]
            kq = DB.du_bao_tuong_lai(LS.BO_SACH, so_ngay, model_id=mid, buoc_phut=buoc, chuc_nang=cn,
                                     ghi_log=lambda *_: None)
            KHO.luu_ket_qua(kq, "tu_dong", khoa=khoa)
        KHO.lich_ghi(khoa, cn, moc, "THANH_CONG", lan, nay, bay_gio_vn())
        if cn != "FC-01":
            log(f"Du bao theo lich {cn} ({moc:%d/%m %H:%M}): xong")
    except Exception as e:                  # noqa: BLE001
        KHO.lich_ghi(khoa, cn, moc, "LOI", lan, nay, bay_gio_vn(), str(e)[:300])
        log(f"Du bao theo lich {cn} ({moc:%d/%m %H:%M}): LOI lan {lan}/{SO_LAN_THU}. {str(e)[:200]}")


def quet(phat_hanh_4h, log):
    t = bay_gio_vn()
    for cn in TRE_TOI_DA:
        qua = [m for m in cac_moc(cn, t) if m <= t]
        if qua and t - qua[-1] <= TRE_TOI_DA[cn]:
            chay_mot_luot(cn, qua[-1], phat_hanh_4h, log)


def ke_tiep():
    t = bay_gio_vn()
    return {cn: str(min(m for m in cac_moc(cn, t) if m > t)) for cn in TRE_TOI_DA}


def bat_dau(phat_hanh_4h, log):
    def vong():
        while True:
            try:
                quet(phat_hanh_4h, log)
            except Exception as e:          # noqa: BLE001
                log(f"LOI bo lich du bao: {e}")
            time.sleep(20)
    threading.Thread(target=vong, daemon=True, name="lich-du-bao").start()
