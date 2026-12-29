"""
hieu_chinh_buc_xa.py
Hoc hieu chinh buc xa du bao tu nhieu nguon (Open-Meteo luu tru) theo ba muc, va so sanh
voi cach dang dung (trung vi cac nguon). Danh gia trung thuc: khong bao gio dung du lieu
ma tai thoi diem phat hanh du bao chua co.

  MUC 0  (moc so sanh)
    trung_vi_tho     trung vi cac nguon, chua sua gi -- cach du_bao_tuong_lai.py dang dung
    nguon_tot_nhat   mot nguon don, chon theo sai so tren du lieu qua khu

  MUC 1  trong_so      Trung binh co trong so, CAP NHAT MOI NGAY.
                       Nguon nao gan day doan dung hon thi trong so cao hon. Trong so tinh
                       tu sai so qua khu, sai so cu bi "quen dan" theo he so LAMBDA moi ngay.

  MUC 2  sua_sai_lech  Sua sai lech tung nguon roi lay trung vi, CAP NHAT MOI NGAY.
                       Moi nguon co cong thuc kt_sua = a + b * kt_nguon, a va b hoc bang
                       binh phuong toi thieu co quen dan va co "neo" ve a = 0, b = 1 khi
                       con it du lieu.

  MUC 3  hoc_may       Cay quyet dinh tang cuong (HistGradientBoosting) hoc tu: chi so troi
                       quang cua tung nguon, trung vi va do phan tan giua cac nguon, do che
                       phu may tung tang, goc cao mat troi, gio trong ngay.
                       HUAN LUYEN LAI MOI THANG tren toan bo qua khu.

Moi muc lam viec tren CHI SO TROI QUANG kt = buc xa / buc xa ngoai khi quyen, khong lam
truc tiep tren W/m2: kt chi phan anh do may, khong mang hinh dang ngay-dem, nen sai lech
cua tung nguon on dinh hon. Ket qua doi lai W/m2 truoc khi cham diem.

CHONG RO RI DU LIEU TUONG LAI (FR-05):
  Du bao tam 1 ngay cho ngay D duoc phat hanh khoang ngay D-1. Luc do moi biet chac
  so do den het ngay D-2. Vi vay moi phep cap nhat cho ngay D chi dung so do den ngay
  D - (tam + 1). Muc 3 bo them (tam + 1) ngay cuoi truoc thang dem ra cham.

Cach chay (tu thu muc goc vsip):
    python tools/hieu_chinh_buc_xa.py               # ca tam 1 ngay va 2 ngay
    python tools/hieu_chinh_buc_xa.py --tam 1

Can: da chay tools/tai_du_bao_luu_tru.py va tools/lam_sach_du_lieu.py.
"""

import argparse
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

GOC_TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(GOC_TOOLS))
import du_bao_tuong_lai as DB      # noqa: E402  dung chung hinh hoc mat troi va quy uoc nhan gio
import hieu_chinh_chung as HC      # noqa: E402  dac trung dung chung voi du bao that

warnings.simplefilter("ignore", RuntimeWarning)

NGUON = HC.NGUON
BIEN_MAY = HC.BIEN_MAY

THIEU_TOI_DA = 0.10          # nguon thieu hon 10% gio ban ngay -> bo khoi tam do
NGUONG_EXT_GIO = HC.NGUONG_EXT_GIO   # W/m2, chi xet gio co buc xa ngoai khi quyen > 50
KT_TOI_DA = HC.KT_TOI_DA

LAMBDA = 0.97                # he so quen moi ngay; 0.97 -> du lieu 23 ngay truoc con nua trong luong
ETA = 40.0                   # do "gat" cua trong so muc 1, don vi 1/kt
RIDGE = 30.0                 # do neo muc 2 ve a = 0, b = 1, tuong duong 30 gio du lieu
MIN_GIO_HOC_MUC3 = 1500      # muc 3 can it nhat chung nay gio de hoc


# ================================================================ du lieu
ext_theo_gio = HC.ext_theo_gio


def buc_xa_do_theo_gio(duong_sach, chi_muc):
    """Buc xa DO tai nha may, gop ve cung khoang thoi gian voi tung gia tri gio cua NWP.

    Bo du lieu sach chua so do tuc thoi tai moc 15 phut. Bon moc nam trong khoang
    (T + TAM - 30, T + TAM + 30] la T + TAM - 15, T + TAM, T + TAM + 15, T + TAM + 30.
    Chi lay gio du ca bon moc. KHONG loc theo cot 'sach': lenh A0 chi kim cong suat,
    buc xa do van dung.
    """
    g = pd.read_parquet(duong_sach)["ghi_wm2"]
    t = DB.TAM_CUA_SO_PHUT
    m = np.vstack([g.reindex(chi_muc + pd.Timedelta(minutes=t + x)).values.astype(float)
                   for x in (-15, 0, 15, 30)])
    v = m.mean(axis=0)
    v[np.isnan(m).any(axis=0)] = np.nan
    return pd.Series(v, index=chi_muc, name="do_wm2")


def chuan_bi(duong_nwp, duong_sach, tam):
    d = pd.read_parquet(duong_nwp)
    d = d[(d["tam_ngay"] == tam) & d["mo_hinh"].isin(NGUON)]
    chi_muc = pd.date_range(d["ts_local"].min(), d["ts_local"].max(), freq="1h")

    ext = ext_theo_gio(chi_muc)
    ngay = ext > NGUONG_EXT_GIO

    ghi = d.pivot(index="ts_local", columns="mo_hinh", values="shortwave_radiation").reindex(chi_muc)
    thieu = ghi[ngay].isna().mean()
    nguon = [n for n in NGUON if n in ghi.columns and thieu[n] <= THIEU_TOI_DA]
    bo = [f"{n} (thieu {thieu[n]*100:.0f}%)" for n in NGUON if n in ghi.columns and n not in nguon]
    print(f"  Nguon dung: {', '.join(nguon)}")
    if bo:
        print(f"  Nguon bo  : {', '.join(bo)}")

    kt = HC.tinh_kt(ghi[nguon], ext)
    may = pd.DataFrame({b: d.pivot(index="ts_local", columns="mo_hinh", values=b)
                           .reindex(chi_muc)[nguon].median(axis=1) for b in BIEN_MAY})

    do = buc_xa_do_theo_gio(duong_sach, chi_muc)
    kt_do = (do / ext).clip(0, KT_TOI_DA).where(ngay)

    # dac trung cho muc 3 -- DUNG CHUNG ham voi du bao that
    F = HC.tao_dac_trung(kt, may, chi_muc)

    co_du_nguon = kt.notna().sum(axis=1) >= int(np.ceil(len(nguon) / 2))
    print(f"  Gio ban ngay: {int(ngay.sum()):,}   co so do: {int((ngay & do.notna()).sum()):,}")
    return {"chi_muc": chi_muc, "ext": ext, "ngay": ngay, "nguon": nguon,
            "kt": kt, "kt_do": kt_do, "do": do, "F": F, "co_du_nguon": co_du_nguon}


# ================================================================ muc 1 -- trong so
def muc_1_trong_so(kt, kt_do, tre_ngay):
    loi = kt.sub(kt_do, axis=0).abs()
    loi_ngay = loi.groupby(loi.index.normalize()).mean()
    # nguon thieu trong ngay -> gan sai so trung binh cua cac nguon khac (trung lap, khong thuong khong phat)
    loi_ngay = loi_ngay.apply(lambda r: r.fillna(r.mean()), axis=1).dropna(how="all")

    du_bao = pd.Series(np.nan, index=kt.index)
    lich_su = []
    for ngay_D, x in kt.groupby(kt.index.normalize()):
        biet = loi_ngay[loi_ngay.index <= ngay_D - pd.Timedelta(days=tre_ngay)]
        if len(biet) == 0:
            w = pd.Series(1.0, index=kt.columns)
        else:
            tuoi = (ngay_D - biet.index).days.values
            quen = LAMBDA ** tuoi
            tb = biet.mul(quen, axis=0).sum() / quen.sum()
            w = np.exp(-ETA * (tb - tb.min()))
        w = w / w.sum()
        ww = x.notna().values * w.values
        tong = ww.sum(axis=1)
        du_bao.loc[x.index] = np.where(tong > 0, (x.fillna(0).values * ww).sum(axis=1) / tong, np.nan)
        lich_su.append(w.rename(ngay_D))
    return du_bao, pd.DataFrame(lich_su)


# ================================================================ muc 2 -- sua sai lech
def muc_2_sua_sai_lech(kt, kt_do, tre_ngay):
    ngay_cua_gio = kt.index.normalize()
    cac_ngay = pd.DatetimeIndex(sorted(set(ngay_cua_gio)))
    # dong gop moi ngay vao cac tong binh phuong toi thieu: [so gio, Sx, Sy, Sxx, Sxy]
    gop = np.zeros((len(cac_ngay), kt.shape[1], 5))
    vi_tri = {n: i for i, n in enumerate(cac_ngay)}
    for j, c in enumerate(kt.columns):
        x, y = kt[c], kt_do
        ok = (x.notna() & y.notna()).values
        s = (pd.DataFrame({"n": 1.0, "sx": x, "sy": y, "sxx": x * x, "sxy": x * y})[ok]
               .groupby(ngay_cua_gio[ok]).sum())
        for ngay_k, r in s.iterrows():
            gop[vi_tri[ngay_k], j] = r[["n", "sx", "sy", "sxx", "sxy"]].values

    du_bao = pd.Series(np.nan, index=kt.index)
    he_so = []
    for i, ngay_D in enumerate(cac_ngay):
        biet = cac_ngay <= ngay_D - pd.Timedelta(days=tre_ngay)
        if biet.any():
            quen = LAMBDA ** (ngay_D - cac_ngay[biet]).days.values
            S = (gop[biet] * quen[:, None, None]).sum(axis=0)          # nguon x 5
        else:
            S = np.zeros((kt.shape[1], 5))
        a = np.zeros(kt.shape[1])
        b = np.ones(kt.shape[1])
        for j in range(kt.shape[1]):
            n, sx, sy, sxx, sxy = S[j]
            A = np.array([[sxx + RIDGE, sx], [sx, n + RIDGE]])
            v = np.array([sxy + RIDGE * 1.0, sy])
            try:
                b[j], a[j] = np.linalg.solve(A, v)
            except np.linalg.LinAlgError:
                pass
        hang = ngay_cua_gio == ngay_D
        x = kt.loc[hang]
        sua = (x * b + a).clip(0, KT_TOI_DA)
        du_bao.loc[hang] = sua.median(axis=1).values
        he_so.append(pd.Series(np.r_[a, b], index=[f"a_{c}" for c in kt.columns]
                               + [f"b_{c}" for c in kt.columns], name=ngay_D))
    return du_bao, pd.DataFrame(he_so)


# ================================================================ muc 3 va nguon don -- theo thang
def muc_3_va_nguon_don(dl, cac_thang_cham, tre_ngay):
    from sklearn.ensemble import HistGradientBoostingRegressor

    F, kt, kt_do = dl["F"], dl["kt"], dl["kt_do"]
    m3 = pd.Series(np.nan, index=F.index)
    don = pd.Series(np.nan, index=F.index)
    nhat_ky = []
    for thang in cac_thang_cham:
        bat_dau = thang.start_time
        cat = bat_dau - pd.Timedelta(days=tre_ngay)
        hoc = (F.index < cat) & kt_do.notna() & dl["ngay"] & dl["co_du_nguon"]
        cham = (F.index.to_period("M") == thang) & dl["ngay"]
        if hoc.sum() < MIN_GIO_HOC_MUC3:
            nhat_ky.append({"thang": str(thang), "gio_hoc": int(hoc.sum()), "ghi_chu": "bo qua -- it du lieu"})
            continue
        # nguon don tot nhat tren qua khu
        mae = kt[hoc].sub(kt_do[hoc], axis=0).abs().mean()
        tot = mae.idxmin()
        don[cham] = kt.loc[cham, tot]
        # muc 3
        mo = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                           min_samples_leaf=40, l2_regularization=1.0,
                                           random_state=0)
        # bo cot toan o trong hoac chi co mot gia tri tren tap hoc -- thu vien khong chia
        # nguong duoc tren cot nhu vay (vi du nguon chua co du lieu o giai doan dau)
        cot = [c for c in F.columns if F.loc[hoc, c].nunique(dropna=True) > 1]
        bo_cot = [c for c in F.columns if c not in cot]
        mo.fit(F.loc[hoc, cot].values, kt_do[hoc].values)
        m3[cham] = np.clip(mo.predict(F.loc[cham, cot].values), 0, KT_TOI_DA)
        nhat_ky.append({"thang": str(thang), "gio_hoc": int(hoc.sum()), "nguon_tot_nhat": tot,
                        "cot_bo": ", ".join(bo_cot)})
    return m3, don, pd.DataFrame(nhat_ky)


# ================================================================ mo hinh cuoi de du bao that
def luu_mo_hinh_cuoi(dl, tam, trong_so, tong):
    """Hoc muc 3 tren TOAN BO du lieu co so do roi luu goi cho du_bao_tuong_lai.py.

    Giong nguyen tac cua mo hinh nha may: goc truot de DO cach lam, do xong thi hoc lai
    tren toan bo lich su -- phan moi nhat la phan gan ngay mai nhat.
    """
    from sklearn.ensemble import HistGradientBoostingRegressor
    from datetime import datetime, timezone

    F, kt_do = dl["F"], dl["kt_do"]
    hoc = kt_do.notna() & dl["ngay"] & dl["co_du_nguon"]
    cot = [c for c in F.columns if F.loc[hoc, c].nunique(dropna=True) > 1]
    mo = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                       min_samples_leaf=40, l2_regularization=1.0,
                                       random_state=0)
    mo.fit(F.loc[hoc, cot].values, kt_do[hoc].values)
    chi_so = tong.set_index("cach")[["MAE_Wm2", "cai_thien_so_voi_trung_vi_%"]].round(2).to_dict("index")
    sdl = {
        "huan_luyen_luc": datetime.now(timezone.utc).isoformat(),
        "so_gio_hoc": int(hoc.sum()),
        "pham_vi": [str(F.index[hoc].min()), str(F.index[hoc].max())],
        "danh_gia_goc_truot": chi_so,
        "trang_thai": "da_ghi_nhan_CHUA_phe_duyet",
    }
    p = HC.luu_goi(tam, mo, cot, dl["nguon"], trong_so.iloc[-1].to_dict(), sdl)
    print(f"\n  Da luu goi hieu chinh MOI: {p.name}  -- CHUA phe duyet, chua duoc dung.")
    print("  Xem ket qua danh gia o tren roi phe duyet o muc 6 tren trang web (FR-06).")
    print(f"  (hoc tren {int(hoc.sum()):,} gio, {len(cot)} dac trung, {len(dl['nguon'])} nguon)")


# ================================================================ cham diem
def chi_so(du_bao_wm2, do_wm2):
    e = du_bao_wm2 - do_wm2
    return {"n_gio": int(len(e)), "MAE_Wm2": float(e.abs().mean()),
            "RMSE_Wm2": float(np.sqrt((e ** 2).mean())), "Bias_Wm2": float(e.mean())}


def chay_mot_tam(duong_nwp, duong_sach, tam, out_dir):
    print("\n" + "=" * 78)
    print(f"TAM DU BAO {tam} NGAY")
    print("=" * 78)
    dl = chuan_bi(duong_nwp, duong_sach, tam)
    tre = tam + 1
    kt, kt_do = dl["kt"], dl["kt_do"]

    print("  Muc 1 -- trong so cap nhat moi ngay ...")
    m1, trong_so = muc_1_trong_so(kt, kt_do, tre)
    print("  Muc 2 -- sua sai lech tung nguon, cap nhat moi ngay ...")
    m2, he_so = muc_2_sua_sai_lech(kt, kt_do, tre)

    cac_thang = sorted(set(dl["chi_muc"].to_period("M")))
    print("  Muc 3 -- hoc may, huan luyen lai moi thang ...")
    m3, don, nk3 = muc_3_va_nguon_don(dl, cac_thang, tre)
    if "nguon_tot_nhat" in nk3.columns:
        thang_cham = [pd.Period(t, "M") for t in nk3.loc[nk3["nguon_tot_nhat"].notna(), "thang"]]
    else:
        thang_cham = []
    if not thang_cham:
        print("  Khong co thang nao du du lieu de cham.")
        return None

    kt_pp = pd.DataFrame({
        "trung_vi_tho": kt.median(axis=1),
        "nguon_tot_nhat": don,
        "muc1_trong_so": m1,
        "muc2_sua_sai_lech": m2,
        "muc3_hoc_may": m3,
    })
    ext, do = dl["ext"], dl["do"]
    wm2 = kt_pp.mul(ext, axis=0)

    # CUNG mot tap gio cho moi cach: thang dem ra cham, ban ngay, co so do, du nguon, moi cach deu co gia tri
    cham = (dl["chi_muc"].to_period("M").isin(thang_cham) & dl["ngay"] & do.notna()
            & dl["co_du_nguon"] & wm2.notna().all(axis=1))
    print(f"  Thang cham: {thang_cham[0]} -> {thang_cham[-1]}   so gio cham chung: {int(cham.sum()):,}"
          f"   buc xa do trung binh: {do[cham].mean():.0f} W/m2")

    tong = []
    for pp in wm2.columns:
        tong.append({"tam_ngay": tam, "cach": pp, **chi_so(wm2.loc[cham, pp], do[cham])})
    tong = pd.DataFrame(tong)
    goc = tong.loc[tong["cach"] == "trung_vi_tho", "MAE_Wm2"].iloc[0]
    tong["cai_thien_so_voi_trung_vi_%"] = (goc - tong["MAE_Wm2"]) / goc * 100

    theo_thang = []
    for t in thang_cham:
        mt = cham & (dl["chi_muc"].to_period("M") == t)
        if mt.sum() == 0:
            continue
        for pp in wm2.columns:
            theo_thang.append({"tam_ngay": tam, "thang": str(t), "cach": pp,
                               **chi_so(wm2.loc[mt, pp], do[mt])})
    theo_thang = pd.DataFrame(theo_thang)

    print()
    print(tong.drop(columns=["tam_ngay"]).round(1).to_string(index=False))
    print("\n  MAE theo thang (W/m2):")
    print(theo_thang.pivot(index="thang", columns="cach", values="MAE_Wm2")
          [list(wm2.columns)].round(1).to_string())
    print("\n  Trong so muc 1 o ngay cuoi cung (nguon nao dang duoc tin nhat):")
    print("   " + "  ".join(f"{c}: {v:.2f}" for c, v in
                            trong_so.iloc[-1].sort_values(ascending=False).items()))

    ket_qua = wm2.copy()
    ket_qua["do_wm2"] = do
    ket_qua["ext_wm2"] = ext
    ket_qua["dem_ra_cham"] = cham
    ket_qua["tam_ngay"] = tam
    ket_qua.index.name = "ts_local"
    trong_so.index.name = "ngay"
    he_so.index.name = "ngay"
    trong_so.to_csv(out_dir / f"hieu_chinh_trong_so_muc1_tam{tam}.csv", encoding="utf-8-sig")
    luu_mo_hinh_cuoi(dl, tam, trong_so, tong)
    he_so.to_csv(out_dir / f"hieu_chinh_he_so_muc2_tam{tam}.csv", encoding="utf-8-sig")
    return tong, theo_thang, ket_qua


# ================================================================ main
def main():
    goc = GOC_TOOLS.parent
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--nwp", default=str(goc / "data" / "du_bao_luu_tru" / "nwp_luu_tru.parquet"))
    ap.add_argument("--du-lieu", default=str(goc / "data" / "dataset" / "bo_du_lieu_15min_sach.parquet"))
    ap.add_argument("--tam", type=int, nargs="+", default=[1, 2], choices=[1, 2])
    a = ap.parse_args()

    for p in (a.nwp, a.du_lieu):
        if not Path(p).exists():
            sys.exit(f"Khong thay {p}")
    out_dir = goc / "data" / "thu_nghiem"
    out_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 78)
    print("HOC HIEU CHINH BUC XA DU BAO -- muc 1, 2, 3 so voi trung vi cac nguon")
    print(f"Quy uoc nhan gio Open-Meteo: tam khoang = {DB.TAM_CUA_SO_PHUT:+d} phut so voi nhan")
    print("=" * 78)

    tong_all, thang_all, kq_all = [], [], []
    for tam in a.tam:
        r = chay_mot_tam(a.nwp, a.du_lieu, tam, out_dir)
        if r is None:
            continue
        tong_all.append(r[0])
        thang_all.append(r[1])
        kq_all.append(r[2])
    if not tong_all:
        sys.exit("Khong co ket qua.")

    pd.concat(tong_all).to_csv(out_dir / "hieu_chinh_buc_xa_tong_hop.csv", index=False, encoding="utf-8-sig")
    pd.concat(thang_all).to_csv(out_dir / "hieu_chinh_buc_xa_theo_thang.csv", index=False, encoding="utf-8-sig")
    pd.concat(kq_all).to_parquet(goc / "data" / "du_bao_luu_tru" / "buc_xa_hieu_chinh_gio.parquet")
    print("\n" + "=" * 78)
    print("Da ghi:")
    print(f"  {out_dir / 'hieu_chinh_buc_xa_tong_hop.csv'}")
    print(f"  {out_dir / 'hieu_chinh_buc_xa_theo_thang.csv'}")
    print(f"  {out_dir}/hieu_chinh_trong_so_muc1_tam*.csv   (trong so tung ngay)")
    print(f"  {out_dir}/hieu_chinh_he_so_muc2_tam*.csv      (he so a, b tung ngay)")
    print(f"  {goc / 'data' / 'du_bao_luu_tru' / 'buc_xa_hieu_chinh_gio.parquet'}")
    print("MAE = sai so tuyet doi trung binh, RMSE = can bac hai sai so binh phuong trung binh,")
    print("Bias = sai lech trung binh co dau (duong = du bao cao hon thuc te). Don vi W/m2.")
    print("=" * 78)


if __name__ == "__main__":
    main()
