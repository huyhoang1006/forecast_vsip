"""
danh_gia_chuoi_cong_suat.py
Danh gia TRON CHUOI du bao ngay mai (FC-02) den tan CONG SUAT:

    buc xa du bao theo gio (5 cach, tu hieu_chinh_buc_xa.py)
        -> doi sang 15 phut (du_bao_tuong_lai.gio_sang_15p, dung quy uoc nhan gio da sua)
        -> mo hinh nha may (buc xa -> cong suat)
        -> so voi cong suat THUC tren cac o SACH (khong bi A0, du so lieu)

Them mot dong "TRAN": dua buc xa DO THAT vao mo hinh nha may. Day la muc tot nhat co the
neu du bao thoi tiet hoan hao -- cho biet sai so con lai thuoc ve thoi tiet bao nhieu,
thuoc ve mo hinh nha may bao nhieu.

CHONG RO RI: voi moi thang dem ra cham, mo hinh nha may duoc huan luyen LAI chi tren
du lieu truoc thang do (tru them tam + 1 ngay), giong cach hieu chinh buc xa.
Mo hinh nha may hoc tu buc xa DO, chi tren o sach -- dung nhu khi van hanh that.

Cach chay (tu thu muc goc vsip, sau khi da chay hieu_chinh_buc_xa.py):
    python tools/danh_gia_chuoi_cong_suat.py
"""

import argparse
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

GOC_TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(GOC_TOOLS))
import du_bao_tuong_lai as DB          # noqa: E402
import huan_luyen_mo_hinh as H         # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)

CACH = ["trung_vi_tho", "nguon_tot_nhat", "muc1_trong_so", "muc2_sua_sai_lech", "muc3_hoc_may"]
TEN = {
    "TRAN_buc_xa_do_that": "TRAN: buc xa do that (du bao thoi tiet hoan hao)",
    "trung_vi_tho": "Trung vi cac nguon (dang dung)",
    "nguon_tot_nhat": "Nguon don tot nhat",
    "muc1_trong_so": "Muc 1: trong so",
    "muc2_sua_sai_lech": "Muc 2: sua sai lech",
    "muc3_hoc_may": "Muc 3: hoc may",
}


def nap_bo_du_lieu_sach(duong):
    """Bo du lieu 15 phut; cong suat o ban ngay KHONG sach -> NaN (giong web/app.py)."""
    o = pd.read_parquet(duong).sort_index()
    bo = o["ban_ngay"].astype(bool) & ~o["sach"].astype(bool)
    o["p_hoc"] = o["p_ac_mw"].where(~bo)
    return o


def huan_luyen_nha_may(o, cat, cols):
    """Mo hinh nha may hoc tren du lieu truoc moc 'cat'. Dung lai DB.huan_luyen."""
    d = o[o.index < cat].copy()
    d["p_ac_mw"] = d["p_hoc"]
    mo, nen_dem, n, _ = DB.huan_luyen(d, cols, "gbm", ghi_log=lambda *_: None)
    return mo, nen_dem, n


def du_doan_cong_suat(mo, nen_dem, khung, cols):
    X = khung[cols].values.astype(float)
    p = np.full(len(khung), np.nan)
    ok = np.isfinite(X).all(axis=1)
    if ok.any():
        p[ok] = np.clip(mo.predict(X[ok]), 0.0, H.CAP_AC)
    return H.ap_nen_dem(p, khung["sol_elev"].values, nen_dem)


def danh_gia_mot_tam(o, bx, tam, cols):
    print("\n" + "=" * 78)
    print(f"TAM DU BAO {tam} NGAY")
    print("=" * 78)
    b = bx[bx["tam_ngay"] == tam]
    thang_cham = sorted(set(b.index[b["dem_ra_cham"].astype(bool)].to_period("M")))
    tre = pd.Timedelta(days=tam + 1)

    hang = []
    for thang in thang_cham:
        t0, t1 = thang.start_time, thang.end_time
        cham = o[(o.index >= t0) & (o.index <= t1)]
        if cham["sach"].sum() < 50:
            continue
        mo, nen_dem, n_hoc = huan_luyen_nha_may(o, t0 - tre, cols)
        chi_muc = cham.index

        du_doan = {}
        # TRAN: buc xa do that, hinh hoc mat troi tai chinh moc do
        du_doan["TRAN_buc_xa_do_that"] = du_doan_cong_suat(mo, nen_dem, cham, cols)
        # 5 cach du bao: gio -> 15 phut qua gio_sang_15p
        bt = b[(b.index >= t0 - pd.Timedelta(hours=3)) & (b.index <= t1 + pd.Timedelta(hours=3))]
        for c in CACH:
            nwp = pd.DataFrame({"ghi": bt[c]}).dropna()
            if len(nwp) < 24:
                du_doan[c] = np.full(len(chi_muc), np.nan)
                continue
            k = DB.gio_sang_15p(nwp, chi_muc)
            du_doan[c] = du_doan_cong_suat(mo, nen_dem, k, cols)

        bang = pd.DataFrame(du_doan, index=chi_muc)
        bang["thuc_te"] = cham["p_ac_mw"]
        bang["ghi_do"] = cham["ghi_wm2"]
        bang["sach"] = cham["sach"].astype(bool) & (cham["sol_elev"] > H.NGUONG_ELEV_NGAY)
        bang["thang"] = str(thang)
        bang["n_hoc_nha_may"] = n_hoc
        hang.append(bang)
        print(f"  {thang}: mo hinh nha may hoc {n_hoc:,} o, cham {int(bang['sach'].sum()):,} o sach")

    if not hang:
        print("  Khong co thang nao de cham.")
        return None, None, None
    tat_ca = pd.concat(hang)
    cot_dd = ["TRAN_buc_xa_do_that"] + CACH
    # CUNG mot tap o cho moi cach
    ok = tat_ca["sach"] & tat_ca[cot_dd + ["thuc_te"]].notna().all(axis=1)
    t = tat_ca[ok]
    print(f"\n  So o 15 phut cham chung: {len(t):,}   (cong suat thuc trung binh {t['thuc_te'].mean():.2f} MW)")

    tong = []
    for c in cot_dd:
        cs = H.tinh_chi_so(t["thuc_te"].values, t[c].values, t["ghi_do"].values)
        tong.append({"tam_ngay": tam, "cach": c, "ten": TEN[c], **cs})
    tong = pd.DataFrame(tong)
    goc = tong.loc[tong["cach"] == "trung_vi_tho", "NMAE_%"].iloc[0]
    tong["cai_thien_so_voi_dang_dung_%"] = (goc - tong["NMAE_%"]) / goc * 100

    theo_thang = []
    for th, g in t.groupby("thang"):
        for c in cot_dd:
            cs = H.tinh_chi_so(g["thuc_te"].values, g[c].values, g["ghi_do"].values)
            theo_thang.append({"tam_ngay": tam, "thang": th, "cach": c, **cs})
    theo_thang = pd.DataFrame(theo_thang)

    cot_in = ["ten", "n", "MAE", "RMSE", "NMAE_%", "Bias", "R2", "cai_thien_so_voi_dang_dung_%"]
    pd.set_option("display.width", 220)
    print()
    print(tong[cot_in].round(3).to_string(index=False))
    print("\n  NMAE theo thang (%):")
    print(theo_thang.pivot(index="thang", columns="cach", values="NMAE_%")[cot_dd].round(2).to_string())

    tat_ca["tam_ngay"] = tam
    return tong, theo_thang, tat_ca


def main():
    goc = GOC_TOOLS.parent
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--du-lieu", default=str(goc / "data" / "dataset" / "bo_du_lieu_15min_sach.parquet"))
    ap.add_argument("--buc-xa", default=str(goc / "data" / "du_bao_luu_tru" / "buc_xa_hieu_chinh_gio.parquet"))
    ap.add_argument("--tam", type=int, nargs="+", default=[1, 2], choices=[1, 2])
    a = ap.parse_args()
    for p in (a.du_lieu, a.buc_xa):
        if not Path(p).exists():
            sys.exit(f"Khong thay {p}")

    print("=" * 78)
    print("DANH GIA TRON CHUOI: buc xa du bao -> mo hinh nha may -> CONG SUAT")
    print("Chi cham tren o SACH (khong bi A0, du so lieu), ban ngay.")
    print("=" * 78)
    o = nap_bo_du_lieu_sach(a.du_lieu)
    bx = pd.read_parquet(a.buc_xa)
    cols = H.dac_trung_nha_may(o, bo_nhiet=True)
    print(f"  Bien dau vao mo hinh nha may: {', '.join(cols)}")

    out = goc / "data" / "thu_nghiem"
    out.mkdir(parents=True, exist_ok=True)
    tong_all, thang_all, chi_tiet = [], [], []
    for tam in a.tam:
        r = danh_gia_mot_tam(o, bx, tam, cols)
        if r[0] is None:
            continue
        tong_all.append(r[0])
        thang_all.append(r[1])
        chi_tiet.append(r[2])
    if not tong_all:
        sys.exit("Khong co ket qua.")
    pd.concat(tong_all).to_csv(out / "danh_gia_chuoi_cong_suat_tong_hop.csv", index=False, encoding="utf-8-sig")
    pd.concat(thang_all).to_csv(out / "danh_gia_chuoi_cong_suat_theo_thang.csv", index=False, encoding="utf-8-sig")
    pd.concat(chi_tiet).to_parquet(out / "danh_gia_chuoi_cong_suat_chi_tiet.parquet")
    print("\n" + "=" * 78)
    print("Da ghi:")
    for f in ("danh_gia_chuoi_cong_suat_tong_hop.csv", "danh_gia_chuoi_cong_suat_theo_thang.csv",
              "danh_gia_chuoi_cong_suat_chi_tiet.parquet"):
        print(f"  {out / f}")
    print("MAE, RMSE, Bias don vi MW. NMAE = MAE chia cong suat dat (%). R2 = he so xac dinh.")
    print("=" * 78)


if __name__ == "__main__":
    main()
