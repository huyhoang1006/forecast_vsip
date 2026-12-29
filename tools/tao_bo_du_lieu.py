"""
tao_bo_du_lieu.py
Phan dung chung khi dung bo du lieu: hinh hoc mat troi va co chat luong (FR-04).
Gia tri khong dung duoc thi dat trong (NaN), KHONG BAO GIO gan bang 0.
"""

import numpy as np
import pandas as pd

import cau_hinh as CH

LAT, LON = CH.LAT, CH.LON
KINH_TUYEN_MUI = 105.0
CAP_AC, CAP_DC = CH.CAP_AC, CH.CAP_DC

QC = {"OK": 0, "MISSING": 1, "OUT_OF_RANGE": 2, "SPIKE": 3, "STALE": 4, "LOW_COVERAGE": 5}

# bien chuan -> (nho nhat, lon nhat) hop le. Buc xa cho toi 1500 vi may trang ria nang co the
# day buc xa tuc thoi len tren 1400 W/m2 (da thay that o ngay 20/08/2026).
GIOI_HAN = {
    "p_ac_mw": (-0.05 * CAP_AC, 1.15 * CAP_AC),
    "ghi_wm2": (0.0, 1500.0),
    "ghi_cam_bien_1": (0.0, 1500.0),
    "ghi_cam_bien_2": (0.0, 1500.0),
}
NGUONG_BUC_XA_NGAY = 50.0     # W/m2
DO_PHU_TOI_THIEU = 0.80


def them_hinh_hoc(d):
    """Goc mat troi tinh tu toa do va dong ho, khong lay tu cam bien."""
    doy = d.index.dayofyear.values
    b = 2 * np.pi * (doy - 1) / 365.0
    eot = 229.18 * (0.000075 + 0.001868 * np.cos(b) - 0.032077 * np.sin(b)
                    - 0.014615 * np.cos(2 * b) - 0.040849 * np.sin(2 * b))
    dec = np.radians(23.45) * np.sin(2 * np.pi * (284 + doy) / 365.0)
    phut = d.index.hour.values * 60 + d.index.minute.values + d.index.second.values / 60.0
    ha = np.radians((phut + (LON - KINH_TUYEN_MUI) * 4 + eot - 720) / 4.0)

    lat = np.radians(LAT)
    sin_h = np.sin(lat) * np.sin(dec) + np.cos(lat) * np.cos(dec) * np.cos(ha)
    sin_h = np.clip(sin_h, -1, 1)

    d["sol_elev"] = np.degrees(np.arcsin(sin_h))
    # Goc gio de NGUYEN chua goi ve [-180, 180] o buoc nay. Ly do: gop_len lay
    # trung binh cong tren tung o 15 phut, ma trung binh cong cua goc bi goi la
    # sai -- mot o nam vat qua ranh gioi se cho 179 va -179 ra 0 do, tuc dung
    # bang dau hieu cua giua trua mat troi. Viec goi duoc lam mot lan duy nhat
    # o cuoi gop_len, sau khi da lay trung binh xong (ham goi_goc_gio).
    d["sol_ha"] = np.degrees(ha)                       # am = sang, duong = chieu
    cos_z = np.clip(sin_h, 0, None)
    d["sol_azi"] = np.degrees(np.arctan2(
        np.sin(ha), np.cos(ha) * np.sin(lat) - np.tan(dec) * np.cos(lat)))
    # buc xa ngoai khi quyen tren mat ngang -- dung de chuan hoa, khong can hieu chinh
    d["ghi_ngoai_kq"] = 1361.0 * cos_z
    # chi so troi quang: ty so giua buc xa do va buc xa ngoai khi quyen.
    # Ban dem dat bang 0 chu khong phai NaN -- neu de NaN thi moi dong ban dem se bi
    # loai khi huan luyen, va mo hinh FC-01 se khong bao gio nhin thay ban dem.
    with np.errstate(invalid="ignore", divide="ignore"):
        kt = np.where(d["ghi_ngoai_kq"] > 20, d["ghi_wm2"] / d["ghi_ngoai_kq"], 0.0)
    d["kt"] = np.clip(kt, 0, 1.2)
    d.loc[d["ghi_wm2"].isna() & (d["ghi_ngoai_kq"] > 20), "kt"] = np.nan
    return d


def goi_goc_gio(d):
    """Goi sol_ha ve dai chuan [-180, 180] do."""
    if "sol_ha" in d.columns:
        d["sol_ha"] = (d["sol_ha"] + 180.0) % 360.0 - 180.0
    return d


def gan_co_chat_luong(d):
    """Gan ma chat luong cho tung bien tren luoi 1 phut. Gia tri bi loai -> NaN."""
    thong_ke = {}
    ban_ngay = d["ghi_wm2"] > NGUONG_BUC_XA_NGAY
    for bien, (vmin, vmax) in GIOI_HAN.items():
        if bien not in d.columns:
            continue
        q = pd.Series(QC["OK"], index=d.index, dtype="int8")
        q[d[bien].isna()] = QC["MISSING"]
        q[d[bien].notna() & ((d[bien] < vmin) | (d[bien] > vmax))] = QC["OUT_OF_RANGE"]
        if bien.startswith("ghi"):
            khong_doi = d[bien].diff().abs().lt(1e-9)          # cam bien treo gia tri
            chuoi = khong_doi.groupby((~khong_doi).cumsum()).cumsum()
            q[(chuoi > 30) & (q == QC["OK"]) & ban_ngay] = QC["STALE"]
        if bien == "p_ac_mw":
            nhay = d[bien].diff().abs() > 0.5 * CAP_AC         # buoc nhay bat thuong
            q[nhay.fillna(False) & (q == QC["OK"])] = QC["SPIKE"]
        d.loc[q != QC["OK"], bien] = np.nan
        thong_ke[bien] = {int(a): int(b) for a, b in q.value_counts().items()}
    return d, thong_ke
