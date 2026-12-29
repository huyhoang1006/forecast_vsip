"""
tai_du_bao_luu_tru.py
Tai DU BAO THOI TIET DA PHAT HANH TRONG QUA KHU (khong phai so do, khong phai tai phan tich)
tu Open-Meteo Previous Runs API, cho giai doan co so do cua nha may.
Muc dich: tao cac cap "du bao -- thuc do" de hoc truc tuyen hieu chinh buc xa (muc 1, 2, 3).

Dinh nghia cua Open-Meteo:
    bien_previous_day1 = gia tri du bao duoc phat hanh 24 GIO TRUOC thoi diem muc tieu
    bien_previous_day2 = du bao phat hanh 48 GIO TRUOC
  FC-02 (ngay mai, phat hanh 2 lan/ngay) co tam du bao thuc te khoang 18-42 gio,
  nen day1 hoi lac quan, day2 hoi bi quan. Tai CA HAI de so sanh.

  Buc xa cua Open-Meteo la TRUNG BINH CUA GIO TRUOC moc thoi gian (tai lieu ghi
  "averaged over the past hour"). Script nay KIEM CHUNG quy uoc do bang du lieu that:
  so voi buc xa do theo hai cach ghep (gio truoc moc / gio sau moc), cach nao sai so
  nho hon thi do la quy uoc dung.

Cach chay (tu thu muc goc vsip, can Internet):
    python tools/tai_du_bao_luu_tru.py                 # tai tat ca, roi kiem tra
    python tools/tai_du_bao_luu_tru.py --chi-kiem-tra  # khong tai, chi kiem tra lai file da tai
    python tools/tai_du_bao_luu_tru.py --tu 2026-08

Tai lai giua chung duoc: thang nao da co tep tho thi bo qua.

LUU Y BAN QUYEN: goi API mien phi cua Open-Meteo chi cho muc dich PHI THUONG MAI
(nghien cuu cong khai tai co so giao duc duoc tinh la phi thuong mai). Dua vao san
pham thuong mai cho chu dau tu thi phai mua goi API tra phi.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

import cau_hinh as CH
import hieu_chinh_chung as HC

API = "https://previous-runs-api.open-meteo.com/v1/forecast"
LAT, LON = CH.LAT, CH.LON
MUI_GIO_GIO = 7                      # Viet Nam UTC+7, khong co gio mua he

# Bay nguon doc lap da chon loc o nha may Fujiwara
MO_HINH = list(HC.NGUON)

BIEN = [
    "shortwave_radiation",           # buc xa toan phan mat ngang (GHI) -- quan trong nhat
    "direct_radiation", "diffuse_radiation",
    "cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high",
    "temperature_2m", "relative_humidity_2m", "wind_speed_10m",
]
TAM = [1, 2]                          # previous_day1, previous_day2

GIOI_HAN_BUC_XA = 1400.0              # W/m2, cao hon la sai don vi / loi mo hinh
THIEU_TOI_DA = 10.0                   # %, gio ban ngay thieu buc xa cao hon -> loai
CHO_GIUA_HAI_LAN_GOI = 1.5            # giay, ton trong gioi han 600 lan/phut cua goi mien phi
SO_LAN_THU_LAI = 3


# ================================================================ goi API
def goi(mo_hinh, tu_ngay, den_ngay):
    hourly = [f"{b}_previous_day{k}" for k in TAM for b in BIEN]
    tham_so = {
        "latitude": LAT, "longitude": LON,
        "hourly": ",".join(hourly),
        "start_date": tu_ngay, "end_date": den_ngay,
        "timezone": "UTC",
        "models": mo_hinh,
    }
    url = API + "?" + urllib.parse.urlencode(tham_so)
    req = urllib.request.Request(url, headers={"User-Agent": "solar-forecast-vsip/1.0"})
    loi = None
    for lan in range(1, SO_LAN_THU_LAI + 1):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                than = r.read().decode("utf-8", errors="replace").strip()
            if not than:
                raise ValueError("may chu tra ve phan hoi rong")
            return json.loads(than), None
        except urllib.error.HTTPError as e:
            # 400 = mo hinh / bien khong hop le -> khong thu lai, doc ly do tu may chu
            try:
                ly_do = json.loads(e.read().decode("utf-8")).get("reason", str(e))
            except Exception:                                   # noqa: BLE001
                ly_do = str(e)
            if e.code == 400:
                return None, f"HTTP 400: {ly_do}"
            loi = f"HTTP {e.code}: {ly_do}"
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            loi = str(e)
        except ValueError as e:              # phan hoi rong hoac khong phai JSON
            loi = f"phan hoi hong: {e}"
        if lan < SO_LAN_THU_LAI:
            time.sleep(20 * lan)
    return None, loi


def sang_bang(js, mo_hinh):
    """JSON -> bang dai: moi dong = (thoi diem, mo hinh, tam du bao), cot = cac bien."""
    h = (js or {}).get("hourly") or {}
    if not h.get("time"):
        return None
    goc = pd.DataFrame(h)
    ts = pd.to_datetime(goc.pop("time"), utc=True).dt.tz_localize(None)
    khung = []
    for k in TAM:
        duoi = f"_previous_day{k}"
        cot = {c: c[:-len(duoi)] for c in goc.columns if c.endswith(duoi)}
        if not cot:
            continue
        d = goc[list(cot)].rename(columns=cot).apply(pd.to_numeric, errors="coerce")
        d.insert(0, "ts_utc", ts.values)
        d.insert(1, "ts_local", ts.values + np.timedelta64(MUI_GIO_GIO, "h"))
        d.insert(2, "mo_hinh", mo_hinh)
        d.insert(3, "tam_ngay", k)
        khung.append(d)
    return pd.concat(khung, ignore_index=True) if khung else None


# ================================================================ tai
def cac_thang(tu, den):
    return pd.period_range(tu, den, freq="M")


def tai_tat_ca(out_dir, tu, den):
    tho = out_dir / "tho"
    tho.mkdir(parents=True, exist_ok=True)
    nhat_ky = []
    for mo_hinh in MO_HINH:
        print(f"\n  {mo_hinh}")
        for t in cac_thang(tu, den):
            tep = tho / f"{mo_hinh}_{t}.json"
            # Bo qua khi tep da tai SAU khi thang ket thuc it nhat 3 ngay (du lieu da du).
            # Thang dang dien ra hoac vua het thi tai lai de bo sung cac ngay moi.
            if tep.exists():
                tai_luc = pd.Timestamp(tep.stat().st_mtime, unit="s")
                if tai_luc > t.end_time + pd.Timedelta(days=3):
                    print(f"    {t}  da co du, bo qua")
                    continue
                print(f"    {t}  da co nhung chua tron thang -> tai lai")
            hom_nay = pd.Timestamp.now().normalize()
            if t.start_time > hom_nay:
                continue
            a = t.start_time.strftime("%Y-%m-%d")
            b = min(t.end_time.normalize(), hom_nay).strftime("%Y-%m-%d")
            js, loi = goi(mo_hinh, a, b)
            time.sleep(CHO_GIUA_HAI_LAN_GOI)
            if loi:
                print(f"    {t}  LOI  {loi}")
                nhat_ky.append({"mo_hinh": mo_hinh, "thang": str(t), "loi": loi})
                if loi.startswith("HTTP 400"):
                    print("    -> mo hinh khong hop le o API nay, bo qua cac thang con lai")
                    break
                continue
            tep.write_text(json.dumps(js), encoding="utf-8")
            n = len((js.get("hourly") or {}).get("time", []))
            print(f"    {t}  ok  {n} gio")
    if nhat_ky:
        pd.DataFrame(nhat_ky).to_csv(out_dir / "nhat_ky_loi.csv", index=False, encoding="utf-8-sig")


def gop_tep_tho(out_dir):
    khung = []
    for tep in sorted((out_dir / "tho").glob("*.json")):
        mo_hinh = tep.stem.rsplit("_", 1)[0]
        d = sang_bang(json.loads(tep.read_text(encoding="utf-8")), mo_hinh)
        if d is not None:
            khung.append(d)
    if not khung:
        sys.exit("Chua co tep tho nao. Chay lai khong co --chi-kiem-tra.")
    d = (pd.concat(khung, ignore_index=True)
           .drop_duplicates(["ts_utc", "mo_hinh", "tam_ngay"], keep="last")
           .sort_values(["mo_hinh", "tam_ngay", "ts_utc"]))
    d.to_parquet(out_dir / "nwp_luu_tru.parquet", index=False)
    print(f"\n  Da gop {len(d):,} dong -> {out_dir / 'nwp_luu_tru.parquet'}")
    return d


# ================================================================ kiem tra
def buc_xa_do_theo_gio(duong_du_lieu):
    """Buc xa do tai nha may, gop ve gio theo HAI quy uoc de doi chieu voi Open-Meteo.

    Bo du lieu sach lay so do tuc thoi tai moc 15 phut. Trung binh 4 moc
      T-45, T-30, T-15, T     ~ trung binh khoang (T-1h, T]  -> quy uoc 'gio truoc'
      T, T+15, T+30, T+45     ~ trung binh khoang [T, T+1h)  -> quy uoc 'gio sau'
    Chi lay gio du ca 4 moc.
    """
    o = pd.read_parquet(duong_du_lieu)
    g = o["ghi_wm2"]
    luoi = pd.date_range(g.index.min().ceil("1h"), g.index.max().floor("1h"), freq="1h")
    def tb(lech):
        m = np.vstack([g.reindex(luoi + pd.Timedelta(minutes=x)).values.astype(float)
                       for x in lech])
        v = np.nanmean(m, axis=0)
        v[np.isnan(m).any(axis=0)] = np.nan
        return pd.Series(v, index=luoi)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return pd.DataFrame({"do_gio_truoc": tb([-45, -30, -15, 0]),
                             "do_gio_sau": tb([0, 15, 30, 45])})


def kiem_tra(d, out_dir, duong_du_lieu):
    print("\n" + "=" * 78)
    print("KIEM TRA TUNG MO HINH -- tam du bao, do phu, nguong vat ly, sai so so voi do that")
    print("=" * 78)
    co_do = Path(duong_du_lieu).exists()
    if co_do:
        do = buc_xa_do_theo_gio(duong_du_lieu)
    else:
        print(f"  (khong thay {duong_du_lieu} -- chi kiem tra do phu va nguong)")

    hang = []
    for (mh, k), g in d.groupby(["mo_hinh", "tam_ngay"]):
        g = g.set_index("ts_local")
        sw = g["shortwave_radiation"]
        ngay = (g.index.hour >= 7) & (g.index.hour <= 16)      # gio ban ngay ro rang
        thieu = float(sw[ngay].isna().mean() * 100) if ngay.any() else 100.0
        dinh = float(sw.max()) if sw.notna().any() else np.nan
        r = {"mo_hinh": mh, "tam_ngay": k, "so_gio": int(len(g)),
             "tu": str(g.index.min().date()), "den": str(g.index.max().date()),
             "thieu_ban_ngay_%": round(thieu, 1),
             "dinh_W_m2": round(dinh, 0) if np.isfinite(dinh) else None}
        r["dung_duoc"] = bool(thieu <= THIEU_TOI_DA and np.isfinite(dinh)
                              and dinh <= GIOI_HAN_BUC_XA)
        if co_do and r["dung_duoc"]:
            for quy_uoc in ("do_gio_truoc", "do_gio_sau"):
                j = pd.concat([sw.rename("du_bao"), do[quy_uoc].rename("do")], axis=1).dropna()
                j = j[(j["do"] > 20) | (j["du_bao"] > 20)]
                if len(j) < 200:
                    continue
                ten = "truoc" if quy_uoc == "do_gio_truoc" else "sau"
                r[f"n_cap_{ten}"] = int(len(j))
                r[f"MAE_{ten}"] = round(float((j["du_bao"] - j["do"]).abs().mean()), 1)
                r[f"Bias_{ten}"] = round(float((j["du_bao"] - j["do"]).mean()), 1)
        hang.append(r)

    bang = pd.DataFrame(hang).sort_values(["dung_duoc", "tam_ngay", "mo_hinh"],
                                          ascending=[False, True, True])
    pd.set_option("display.width", 220)
    pd.set_option("display.max_columns", 20)
    print(bang.to_string(index=False))
    bang.to_csv(out_dir / "bao_cao_nguon.csv", index=False, encoding="utf-8-sig")

    if co_do and {"MAE_truoc", "MAE_sau"} <= set(bang.columns):
        ok = bang.dropna(subset=["MAE_truoc", "MAE_sau"])
        if len(ok):
            truoc, sau = ok["MAE_truoc"].mean(), ok["MAE_sau"].mean()
            print(f"\n  Quy uoc nhan thoi gian: MAE trung binh 'gio truoc moc' = {truoc:.1f}, "
                  f"'gio sau moc' = {sau:.1f} W/m2")
            print("  -> quy uoc dung la: "
                  + ("GIO TRUOC MOC (dung tai lieu Open-Meteo)" if truoc < sau
                     else "GIO SAU MOC"))
    print(f"\n  Bao cao: {out_dir / 'bao_cao_nguon.csv'}")
    print("  MAE = sai so tuyet doi trung binh (W/m2), Bias = sai lech trung binh co dau "
          "(duong = du bao cao hon thuc te). Chi tinh gio co nang.")


# ================================================================ main
def main():
    goc = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(goc / "data" / "du_bao_luu_tru"))
    ap.add_argument("--du-lieu", default=str(goc / "data" / "dataset" / "bo_du_lieu_15min_sach.parquet"),
                    help="bo du lieu sach, dung lam buc xa do de doi chieu")
    ap.add_argument("--tu", default=None, help="thang dau, mac dinh thang dau cua bo du lieu")
    ap.add_argument("--den", default=pd.Timestamp.now().strftime("%Y-%m"),
                    help="thang cuoi can tai, mac dinh thang hien tai")
    ap.add_argument("--chi-kiem-tra", action="store_true")
    a = ap.parse_args()

    if a.tu is None:
        a.tu = pd.read_parquet(a.du_lieu, columns=["ghi_wm2"]).index.min().strftime("%Y-%m")
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    print("=" * 78)
    print(f"TAI DU BAO LUU TRU OPEN-METEO  {a.tu} -> {a.den}  ({len(MO_HINH)} mo hinh x tam 1, 2 ngay)")
    print("=" * 78)
    if not a.chi_kiem_tra:
        tai_tat_ca(out_dir, a.tu, a.den)
    d = gop_tep_tho(out_dir)
    kiem_tra(d, out_dir, a.du_lieu)


if __name__ == "__main__":
    main()
