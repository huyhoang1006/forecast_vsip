"""
lam_sach_du_lieu.py
Dung bo du lieu 15 phut tu cac tep 1 phut trong data/1phut (doc_may_chu.py tao ra).

Cung cach lam voi nha may Fujiwara:
  - Lay DUNG so do tai moc 15 phut (phut 00, 15, 30, 45), khong lay trung binh. San luong
    e_ac_mwh moi la tich phan cac so do 1 phut trong [t, t+15).
  - Khong co so do tai moc -> de trong (NaN), khong gan 0. Khong xoa dong nao, chi danh dau.
  - Cot sach = ban ngay & du so lieu & khong nghi bi gioi han cong suat. Chi hoc va cham o sach.

Cong suat nha may = TONG cong suat cac cum RTS. Chi cong cac cum co so lieu tot o it nhat 90%
so phut, de tong luon gom cung mot nhom cum; phut nao thieu mot cum trong nhom thi bo ca phut
(cong thieu se cho mot tong thap gia tao).
"""

import hashlib
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import cau_hinh as CH
import doc_may_chu as MC
import tao_bo_du_lieu as T

PHIEN_BAN = "vsip-1.0"
BUOC = "15min"
CAP_AC, CAP_DC = T.CAP_AC, T.CAP_DC
TY_LE_CO_SO_LIEU = 0.90
BO_SACH = CH.GOC / "data" / "dataset" / "bo_du_lieu_15min_sach.parquet"

NGUONG_GHI = 150.0                    # W/m2, duoi muc nay hieu suat dao dong qua manh
DELTA_P_PHANG = 0.00375 * CAP_AC      # cong suat doi it hon the coi nhu dung yen (cung ty le voi Fujiwara)
DELTA_G_DOI = 30.0                    # W/m2, trong khi buc xa doi nhieu hon the
TY_LE_ETA = 0.85
DAI_TOI_THIEU = 3
TRAN_CAT_NGON = 0.95
BIEN_HINH_HOC = ["sol_elev", "sol_ha", "sol_azi", "ghi_ngoai_kq"]


def doc_1_phut():
    tep = sorted(MC.THU_MUC_1P.glob("ETArc*.parquet"))
    if not tep:
        return None, []
    b = pd.concat([pd.read_parquet(p) for p in tep]).sort_index()
    b = b[~b.index.duplicated(keep="last")]
    b.index = b.index + pd.Timedelta(hours=7)                 # UTC -> gio Viet Nam
    luoi = pd.date_range(b.index.min(), b.index.max(), freq="60s", name="ts")
    co = b.index.normalize().unique()
    b = b.reindex(luoi[luoi.normalize().isin(co)])            # khong lap day nhung ngay khong co tep
    b = b.ffill(limit=2)                                      # may chu ghi khi gia tri doi; lap toi da 2 phut

    duoi = "." + CH.DD["cong_suat"]["dai_luong"]
    cum = [c for c in b if c.endswith(duoi)]
    if not cum:
        return None, []
    co_so = b[cum].notna().any(axis=1)
    bo = [c for c in cum if b.loc[co_so, c].notna().mean() < TY_LE_CO_SO_LIEU]
    cum = [c for c in cum if c not in bo]
    if bo:
        print("    Khong tinh vao tong vi thieu so lieu nhieu:", ", ".join(c[:-len(duoi)] for c in bo))
    d = pd.DataFrame(index=b.index)
    d["p_ac_mw"] = b[cum].sum(axis=1, min_count=max(len(cum), 1)) * CH.DD["cong_suat"]["nhan_he_so_ra_mw"]
    for i, c in enumerate(CH.DD["buc_xa"], start=1):
        d[f"ghi_cam_bien_{i}"] = b[c] if c in b else np.nan
    cb = [c for c in d if c.startswith("ghi_cam_bien_")]
    d["ghi_wm2"] = d[cb].mean(axis=1)                         # trung binh cac cam bien con song
    return d, [c[:-len(duoi)] for c in cum]


def gop_len_15_phut(d):
    moc = pd.date_range(d.index.min().ceil(BUOC), d.index.max().floor(BUOC), freq=BUOC)
    moc = moc[moc.isin(d.index)]
    out = d[[c for c in T.GIOI_HAN if c in d] + BIEN_HINH_HOC].reindex(moc)
    g = d["p_ac_mw"].resample(BUOC, label="left", closed="left")
    n = g.count().reindex(moc).fillna(0)
    out["n_mau"], out["do_phu"] = n.astype(int), n / 15.0
    out["e_ac_mwh"] = (g.mean() * 0.25).reindex(moc).where(out["do_phu"] >= T.DO_PHU_TOI_THIEU)
    with np.errstate(invalid="ignore", divide="ignore"):
        kt = np.where(out["ghi_ngoai_kq"] > 20, out["ghi_wm2"] / out["ghi_ngoai_kq"], 0.0)
    out["kt"] = np.clip(kt, 0, 1.2)
    out.loc[out["ghi_wm2"].isna() & (out["ghi_ngoai_kq"] > 20), "kt"] = np.nan
    out = T.goi_goc_gio(out)
    out.index.name = "ts"
    return out


def danh_dau_giu_hinh_dang(o):
    """Cong suat dung yen trong khi buc xa doi, hieu suat thap, keo dai >= 3 o.

    Thuong gap khi nha may bi gioi han cong suat (vi du khong duoc phat nguoc len luoi).
    Muc tham chieu hieu suat = phan vi 95 trong tung dai buc xa 50 W/m2, tinh tren
    cac o co nang. Lay phan vi 95 chu khong lay trung binh, vi trung binh da bi
    cac o bi cat keo xuong.
    """
    p, ghi = o["p_ac_mw"], o["ghi_wm2"]
    co_nang = (o["sol_elev"] > 0) & (ghi > NGUONG_GHI) & p.notna()
    with np.errstate(invalid="ignore", divide="ignore"):
        eta = p / (CAP_DC * ghi / 1000.0)

    canh = np.arange(NGUONG_GHI, 1400.0 + 50.0, 50.0)
    dai = pd.cut(ghi, canh)
    goc = co_nang
    tham_chieu = eta[goc].groupby(dai[goc], observed=True).quantile(0.95).to_dict()
    eta_tc = dai.astype(object).map(tham_chieu).astype(float)

    nghi = (co_nang
            & (p.diff().abs() < DELTA_P_PHANG)
            & (ghi.diff().abs() > DELTA_G_DOI)
            & (eta < TY_LE_ETA * eta_tc)
            & (p < TRAN_CAT_NGON * CAP_AC)).fillna(False)
    nhom = (nghi != nghi.shift()).cumsum()
    do_dai = nghi.groupby(nhom).transform("sum")
    o["co_giu_hinh_dang"] = nghi & (do_dai >= DAI_TOI_THIEU)
    o["eta"] = eta.where(co_nang)
    o["eta_tham_chieu"] = eta_tc.where(co_nang)

    print(f"    o nghi bi gioi han cong suat: {int(o['co_giu_hinh_dang'].sum()):,}")
    return o


def chay():
    """Dung lai toan bo bo du lieu. Tra ve bang 15 phut, hoac None neu chua co so lieu."""
    d, cum = doc_1_phut()
    if d is None or len(d) < 30:
        print("    Chua co so lieu 1 phut nao.")
        return None
    d = T.them_hinh_hoc(d)
    d, tk = T.gan_co_chat_luong(d)
    o = gop_len_15_phut(d)
    o = danh_dau_giu_hinh_dang(o)
    o["ban_ngay"] = o["sol_elev"] > 0
    o["du_so_lieu"] = o["p_ac_mw"].notna() & o["ghi_wm2"].notna()
    o["sach"] = o["ban_ngay"] & o["du_so_lieu"] & ~o["co_giu_hinh_dang"]
    MC.ghi_an_toan(o, BO_SACH)
    h = hashlib.sha256(pd.util.hash_pandas_object(o, index=True).values.tobytes()).hexdigest()
    BO_SACH.with_name(BO_SACH.stem + "_sieu_du_lieu.json").write_text(json.dumps({
        "phien_ban_script": PHIEN_BAN, "tao_luc": datetime.now(timezone.utc).isoformat(),
        "ma_kiem_tra_sha256": h, "so_dong": len(o),
        "pham_vi_thoi_gian": [str(o.index.min()), str(o.index.max())],
        "cac_cum_tinh_vao_tong": cum, "cau_hinh": CH.C, "ma_chat_luong": T.QC,
        "thong_ke_chat_luong_1_phut": tk, "so_o_sach": int(o["sach"].sum()),
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"    Bo du lieu: {len(o):,} o 15 phut, {int(o['sach'].sum()):,} o sach, {len(cum)} cum, "
          f"{o.index.min()} -> {o.index.max()}")
    return o


if __name__ == "__main__":
    chay()
