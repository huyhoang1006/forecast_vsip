"""
hieu_chinh_chung.py
Phan DUNG CHUNG giua huan luyen (hieu_chinh_buc_xa.py) va du bao that (du_bao_tuong_lai.py)
cho viec hieu chinh buc xa du bao tu nhieu nguon.

Ly do tach rieng: dac trung luc huan luyen va luc du bao PHAI tinh bang cung mot doan
code. Neu hai noi tu viet lai, chi can lech mot cot hoac mot quy uoc nhan gio la mo hinh
nhan dau vao khac voi luc hoc ma khong ai biet.

Goi hieu chinh luu tai data/mo_hinh/hieu_chinh_buc_xa_tam{1,2}_<ngay gio>.joblib -- MOI LAN
HOC MOT TEP MOI, khong ghi de. Du bao chi dung goi DA PHE DUYET trong so dang ky van hanh
(tools/quan_ly_van_hanh.py, chuc nang HIEU_CHINH_TAM1 / HIEU_CHINH_TAM2) -- FR-06. Goi gom:
    mo_hinh           muc 3 -- HistGradientBoosting, du doan chi so troi quang
    cot               dung thu tu cot dac trung luc hoc
    nguon             cac nguon du bao mo hinh can
    trong_so_muc1     trong so muc 1 o ngay cuoi -- dung khi thieu nguon
    so_nguon_toi_thieu  it hon so nay thi bo muc 3, lui ve muc 1
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

GOC = Path(__file__).resolve().parent

# Moi nguon chi lay MOT ten -- cac cap *_seamless / *_global tra ve du lieu giong het nhau
NGUON = [
    "ecmwf_ifs025", "ecmwf_aifs025_single", "icon_global", "gem_global",
    "gfs_global", "meteofrance_arpege_world", "ukmo_global_deterministic_10km",
]
TEN_NGUON = {
    "ecmwf_ifs025": "ECMWF IFS 0.25 do",
    "ecmwf_aifs025_single": "ECMWF AIFS (AI)",
    "icon_global": "DWD ICON (Duc)",
    "gem_global": "GEM (Canada)",
    "gfs_global": "NOAA GFS (My)",
    "meteofrance_arpege_world": "ARPEGE (Phap)",
    "ukmo_global_deterministic_10km": "UK Met Office (Anh)",
}
BIEN_MAY = ["cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high"]

NGUONG_EXT_GIO = 50.0      # W/m2, chi hieu chinh gio co buc xa ngoai khi quyen > 50
KT_TOI_DA = 1.2
THU_MUC_GOI = GOC.parent / "data" / "mo_hinh"


def _DB():
    # nap muon de tranh vong lap import: du_bao_tuong_lai cung goi module nay
    import du_bao_tuong_lai as DB
    return DB


# ================================================================ dac trung
def ext_theo_gio(chi_muc):
    """Buc xa ngoai khi quyen trung binh tren DUNG khoang ma gia tri gio cua Open-Meteo dai dien.

    Khoang (T + TAM - 30, T + TAM + 30], TAM = du_bao_tuong_lai.TAM_CUA_SO_PHUT.
    """
    DB = _DB()
    dau, cuoi = DB.TAM_CUA_SO_PHUT - 30, DB.TAM_CUA_SO_PHUT + 30
    luoi = pd.date_range(chi_muc.min() + pd.Timedelta(minutes=dau + 5),
                         chi_muc.max() + pd.Timedelta(minutes=cuoi), freq="5min")
    e = DB._hinh_hoc(luoi)["ghi_ngoai_kq"]
    e = pd.Series(e.values, index=e.index - pd.Timedelta(minutes=cuoi))
    return e.resample("1h", label="right", closed="right").mean().reindex(chi_muc)


def tinh_kt(ghi, ext):
    """Chi so troi quang cua tung nguon. Gio co ext <= NGUONG_EXT_GIO -> NaN."""
    ngay = ext > NGUONG_EXT_GIO
    return ghi.div(ext, axis=0).clip(0, KT_TOI_DA).where(ngay, axis=0)


def tao_dac_trung(kt, may, chi_muc, kt_tung_nguon=None):
    """Bang dac trung cho muc 3.

    kt              chi so troi quang THO cua tung nguon (co the co o trong)
    may             DataFrame gio, cot = BIEN_MAY (trung vi cac nguon)
    kt_tung_nguon   neu co: ban da dien o trong, chi dung cho cac cot kt_<nguon>.
                    Cac cot thong ke (trung vi, lech chuan, bien do) luon tinh tu ban THO.
    """
    DB = _DB()
    hh = DB._hinh_hoc(chi_muc + pd.Timedelta(minutes=DB.TAM_CUA_SO_PHUT))
    F = (kt if kt_tung_nguon is None else kt_tung_nguon).add_prefix("kt_")
    F["kt_trung_vi"] = kt.median(axis=1)
    F["kt_lech_chuan"] = kt.std(axis=1)
    F["kt_bien_do"] = kt.max(axis=1) - kt.min(axis=1)
    for b in BIEN_MAY:
        F[f"may_{b}"] = may[b].reindex(chi_muc) if b in may.columns else np.nan
    F["goc_cao_mat_troi"] = hh["sol_elev"].values
    F["gio"] = chi_muc.hour + chi_muc.minute / 60.0
    return F


# ================================================================ luu / nap goi
def luu_goi(tam, mo_hinh, cot, nguon, trong_so_muc1, sieu_du_lieu):
    """Luu goi thanh tep MOI co dau thoi gian. Trang thai: da ghi nhan, CHUA phe duyet."""
    import joblib
    from datetime import datetime
    THU_MUC_GOI.mkdir(parents=True, exist_ok=True)
    nhan = datetime.now().strftime("%Y%m%d_%H%M%S")
    sieu_du_lieu = {**sieu_du_lieu, "trang_thai": "da_ghi_nhan_CHUA_phe_duyet"}
    goi = {
        "tam": int(tam),
        "mo_hinh": mo_hinh,
        "cot": list(cot),
        "nguon": list(nguon),
        "trong_so_muc1": {k: float(v) for k, v in trong_so_muc1.items()},
        "so_nguon_toi_thieu": int(max(3, np.ceil(len(nguon) / 2))),
        "tam_cua_so_phut": int(_DB().TAM_CUA_SO_PHUT),
        "sieu_du_lieu": sieu_du_lieu,
    }
    p = THU_MUC_GOI / f"hieu_chinh_buc_xa_tam{tam}_{nhan}.joblib"
    joblib.dump(goi, p)
    meta = {k: v for k, v in goi.items() if k != "mo_hinh"}
    meta["ten_mo_hinh"] = f"Hieu chinh buc xa tam {tam} -- {nhan}"
    p.with_suffix(".json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return p


def nap_goi(tam):
    """Nap goi DANG VAN HANH (da phe duyet) cua tam nay. Chua phe duyet goi nao -> None."""
    import joblib
    import quan_ly_van_hanh as QV
    mid = QV.dang_dung(f"HIEU_CHINH_TAM{tam}")
    if not mid:
        return None
    goi = joblib.load(THU_MUC_GOI / f"{mid}.joblib")
    goi["_model_id"] = mid
    return goi


# ================================================================ ap dung khi du bao that
def ap_dung(ghi_gio, may_gio, tam_moi_gio, ghi_log=print):
    """Hieu chinh buc xa du bao theo gio.

    ghi_gio      DataFrame gio (index gio dia phuong), cot = ma nguon, don vi W/m2
    may_gio      DataFrame gio, cot = BIEN_MAY (trung vi cac nguon)
    tam_moi_gio  Series cung index, gia tri 1 hoac 2 -- tam du bao cua tung gio

    Tra ve (Series buc xa gio da hieu chinh W/m2, danh sach mo ta cach dung).
    Gio nao khong hieu chinh duoc (ban dem, rang dong, thieu goi) giu trung vi tho.
    """
    DB = _DB()
    chi_muc = ghi_gio.index
    ext = ext_theo_gio(chi_muc)
    ngay = ext > NGUONG_EXT_GIO
    ket = ghi_gio.median(axis=1)
    mo_ta = []

    for tam in sorted(set(int(t) for t in tam_moi_gio.dropna())):
        hang = (tam_moi_gio == tam) & ngay
        if not hang.any():
            continue
        goi = nap_goi(tam)
        if goi is None:
            mo_ta.append(f"tam {tam}: CHUA CO goi hieu chinh DUOC PHE DUYET -> dung trung vi tho. "
                         f"Phe duyet o muc 6 tren trang web (hoac tools/quan_ly_van_hanh.py).")
            continue
        if goi.get("tam_cua_so_phut") != DB.TAM_CUA_SO_PHUT:
            mo_ta.append(f"tam {tam}: goi hoc voi quy uoc nhan gio {goi.get('tam_cua_so_phut')} "
                         f"khac hien tai {DB.TAM_CUA_SO_PHUT} -> dung trung vi tho. Can hoc lai.")
            continue

        nguon = goi["nguon"]
        kt = tinh_kt(ghi_gio.reindex(columns=nguon), ext)
        co = kt.notna()
        w = pd.Series(goi["trong_so_muc1"]).reindex(nguon).fillna(0.0)
        mau = (co * w).sum(axis=1)
        kt_muc1 = (kt.fillna(0) * w).sum(axis=1) / mau.replace(0, np.nan)

        so_nguon = co.sum(axis=1)
        du = so_nguon >= goi["so_nguon_toi_thieu"]
        # nguon thieu o gio nao thi dien bang ket qua muc 1 cua gio do, chi cho cot rieng
        kt_dien = kt.apply(lambda c: c.fillna(kt_muc1))
        F = tao_dac_trung(kt, may_gio, chi_muc, kt_tung_nguon=kt_dien)
        F = F.reindex(columns=goi["cot"])
        kt3 = pd.Series(np.clip(goi["mo_hinh"].predict(F.values.astype(float)), 0, KT_TOI_DA),
                        index=chi_muc)

        kt_cuoi = kt3.where(du, kt_muc1)
        gia_tri = (kt_cuoi * ext).where(hang)
        ket = ket.where(~(hang & gia_tri.notna()), gia_tri)

        n3 = int((hang & du).sum())
        n1 = int((hang & ~du & kt_muc1.notna()).sum())
        thieu = [TEN_NGUON.get(n, n) for n in nguon if not co.loc[hang, n].any()]
        mo_ta.append(f"tam {tam} [{goi.get('_model_id')}]: muc 3 (hoc may) cho {n3} gio, "
                     f"muc 1 (trong so) cho {n1} gio"
                     + (f"; nguon vang mat: {', '.join(thieu)}" if thieu else ""))
    for m in mo_ta:
        ghi_log(f"  {m}")
    return ket, mo_ta
