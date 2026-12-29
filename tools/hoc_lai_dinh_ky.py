"""
hoc_lai_dinh_ky.py
Hoc lai khi co them NGAY MOI da doc xong. Trang web tu goi; cung chay tay duoc:

    python tools/hoc_lai_dinh_ky.py          # chi hoc khi co ngay moi
    python tools/hoc_lai_dinh_ky.py --ep     # hoc lai ke ca khi khong co ngay moi

  1. Mo hinh nha may, hoc tren TOAN BO o sach (ca ngay cu lan ngay moi):
       it so lieu -> cong thuc he so x buc xa;   du so lieu -> Gradient Boosting
     Cham truoc bang cach giu lai 20% so ngay cuoi, khong cho mo hinh nhin thay.
  2. Hieu chinh buc xa du bao + danh gia tron chuoi: chi khi da co khoang 4-5 thang so do.

Mo hinh moi chi duoc GHI NHAN. Nguoi van hanh phe duyet o muc 6 tren trang web (FR-06).
De khoi day o dia, chi giu 14 mo hinh tu dong gan nhat; mo hinh da tung duoc phe duyet va mo
hinh nguoi dung tu huan luyen khong bao gio bi don.
"""

import argparse
import json
import os
import subprocess
import sys
import warnings
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

GOC_TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(GOC_TOOLS))
import doc_may_chu as MC            # noqa: E402
import du_bao_tuong_lai as DB       # noqa: E402
import huan_luyen_mo_hinh as H      # noqa: E402
import lam_sach_du_lieu as LS       # noqa: E402
import quan_ly_van_hanh as QV       # noqa: E402

GOC = GOC_TOOLS.parent
TRANG_THAI = GOC / "data" / "hoc_lai" / "trang_thai.json"
GIO_HIEU_CHINH_TOI_THIEU = 1700     # gio ban ngay co so do buc xa, khoang 4-5 thang
SO_MO_HINH_GIU = 14
TIEN_TO = "hoc-lai-"


def doc_trang_thai():
    try:
        return json.loads(TRANG_THAI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ghi_trang_thai(tt):
    TRANG_THAI.parent.mkdir(parents=True, exist_ok=True)
    TRANG_THAI.write_text(json.dumps(tt, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def ngay_xong():
    return [r["ten_db"] for r in MC.xem_so() if r["trang_thai"] == "XONG"]


def nap_o_sach():
    o = pd.read_parquet(LS.BO_SACH).sort_index()
    bo = o["ban_ngay"].astype(bool) & ~o["sach"].astype(bool)
    o.loc[bo, "p_ac_mw"] = np.nan
    return o


def cham_ngay_cuoi(o, cols, thuat_toan):
    """Hoc tren 80% so ngay dau, cham tren 20% so ngay cuoi. Khong du ngay thi tra None."""
    ok = o[cols + ["p_ac_mw"]].notna().all(axis=1) & (o["sol_elev"] > H.NGUONG_ELEV_NGAY)
    n_ngay = ok[ok].groupby(ok[ok].index.date).size()
    ngay = list(n_ngay.index[n_ngay >= 20])           # ngay chi co vai o (dau, cuoi chuoi) thi khong dem ra cham
    if len(ngay) < 2:
        return None
    moc = pd.Timestamp(ngay[-max(1, round(len(ngay) * 0.2))])       # 20% ngay cuoi, it nhat 1 ngay
    hoc, cham = ok & (o.index < moc), ok & (o.index >= moc)
    if hoc.sum() < H.mau_toi_thieu(thuat_toan) * 0.6 or cham.sum() < 15:
        return None
    m = H.tao_mo_hinh(250) if thuat_toan == "gbm" else H.tao_thuat_toan(thuat_toan)
    m.fit(o.loc[hoc, cols].values.astype(float), o.loc[hoc, "p_ac_mw"].values)
    p = np.clip(m.predict(o.loc[cham, cols].values.astype(float)), 0, H.CAP_AC)
    cs = H.tinh_chi_so(o.loc[cham, "p_ac_mw"].values, p, o.loc[cham, "ghi_wm2"].values)
    return {"cach_cham": f"giu lai cac o tu {moc:%d/%m/%Y}, mo hinh khong nhin thay", "loc_o_sach": True,
            **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in cs.items()}}


def ghi_danh_gia(tep, dg):
    p = DB.THU_MUC_MO_HINH / Path(tep).with_suffix(".json").name
    m = json.loads(p.read_text(encoding="utf-8"))
    m["danh_gia_goc_truot"] = dg
    p.write_text(json.dumps(m, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def don_mo_hinh_cu(log):
    da_dung = {h.get("model_id") for v in QV.doc().values() for h in v.get("lich_su", [])}
    tu_dong = []
    for p in DB.THU_MUC_MO_HINH.glob("model_*.json"):
        try:
            ten = json.loads(p.read_text(encoding="utf-8")).get("ten_mo_hinh") or ""
        except ValueError:
            continue
        if ten.startswith(TIEN_TO) and p.stem not in da_dung:
            tu_dong.append((p.stat().st_mtime, p.stem))
    for _, mid in sorted(tu_dong, reverse=True)[SO_MO_HINH_GIU:]:
        try:
            QV.xoa(mid, "tu dong don, chua tung duoc phe duyet", nguoi="he thong")
            log(f"  Don mo hinh tu dong cu: {mid}")
        except ValueError:
            pass


def _chay_con(ten_tep, log):
    p = subprocess.run([sys.executable, str(GOC_TOOLS / ten_tep)], cwd=str(GOC), text=True,
                       encoding="utf-8", errors="replace", stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    for d in p.stdout.splitlines()[-12:]:
        log("    " + d)
    if p.returncode:
        log(f"  {ten_tep}: khong chay xong (ma {p.returncode}) -> van dung cach cu.")
    return p.returncode == 0


def hoc_lai(ep=False, log=print):
    warnings.simplefilter("ignore", RuntimeWarning)
    if not LS.BO_SACH.exists():
        log("Chua co bo du lieu -> chua hoc.")
        return None
    xong, tt = ngay_xong(), doc_trang_thai()
    moi = sorted(set(xong) - set(tt.get("da_hoc", [])))
    if not moi and not ep:
        log("Khong co ngay moi -> khong hoc lai.")
        return None
    o = nap_o_sach()
    cols = H.dac_trung_nha_may(o)
    n = int((o[cols + ["p_ac_mw"]].notna().all(axis=1) & (o["sol_elev"] > 0)).sum())
    if n < H.mau_toi_thieu("cong_thuc"):
        log(f"Moi co {n} o ban ngay sach -> chua du de hoc.")
        return None
    thuat_toan = "gbm" if n >= H.mau_toi_thieu("gbm") else "cong_thuc"
    log(f"Hoc lai: {len(moi)} ngay moi, tong {len(xong)} ngay, {n:,} o sach -> {H.THUAT_TOAN[thuat_toan]}")
    kq = DB.huan_luyen_va_luu(o, cols, thuat_toan, ghi_log=log,
                              ten_mo_hinh=f"{TIEN_TO}{datetime.now():%Y%m%d-%H%M%S}")
    dg = cham_ngay_cuoi(o, cols, thuat_toan)
    if dg:
        ghi_danh_gia(kq["tep"], dg)
        log(f"  Cham tren cac ngay cuoi: MAE {dg['MAE']:.3f} MW, NMAE {dg['NMAE_%']:.2f}%")
    # Ghi nhan NGAY khi mo hinh da luu: buc sau co loi thi cung khong hoc lap vo han.
    tt.update({"da_hoc": xong, "lan_hoc_cuoi": datetime.now().isoformat(timespec="seconds"),
               "mo_hinh_moi": kq["tep"], "ten_mo_hinh_moi": kq["ten_mo_hinh"],
               "thuat_toan": thuat_toan, "so_o_sach": n})
    ghi_trang_thai(tt)
    don_mo_hinh_cu(log)

    gio = int((o["ghi_wm2"].notna() & (o["ghi_ngoai_kq"] > 50)).sum() / 4)
    if gio >= GIO_HIEU_CHINH_TOI_THIEU:
        log("Hoc hieu chinh buc xa du bao va danh gia tron chuoi:")
        if (_chay_con("tai_du_bao_luu_tru.py", log) and _chay_con("hieu_chinh_buc_xa.py", log)):
            _chay_con("danh_gia_chuoi_cong_suat.py", log)
    else:
        log(f"  Hieu chinh buc xa du bao: moi co {gio:,}/{GIO_HIEU_CHINH_TOI_THIEU:,} gio so do, "
            "tam dung trung vi cac nguon.")
    return kq


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ep", action="store_true")
    hoc_lai(ap.parse_args().ep)
