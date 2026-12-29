"""
quan_ly_van_hanh.py
Phe duyet va quay lai mo hinh van hanh (FR-06).

Nguyen tac (tai lieu yeu cau, FR-06):
  "Mo hinh huan luyen thanh cong chi duoc ghi nhan ma khong duoc tu dong dua mo hinh vao
   production. Administrator se phe duyet cho mo hinh van hanh chinh thuc dua vao ket qua
   cua chuc nang FR-07."

So dang ky: data/mo_hinh/van_hanh.json
  {
    "FC-02":           {"dang_dung": {...} | null, "lich_su": [ ... ]},
    "HIEU_CHINH_TAM1": {...},
    "HIEU_CHINH_TAM2": {...}
  }
  Moi lan phe duyet hoac quay lai them MOT dong vao lich_su, khong bao gio xoa.
  Sidecar .json cua mo hinh duoc ghi trang thai: DANG_VAN_HANH / DA_THAY_THE.

Dung tu dong lenh:
    python tools/quan_ly_van_hanh.py --xem
    python tools/quan_ly_van_hanh.py --phe-duyet FC-02 model_fa3689893ee7 --ghi-chu "NMAE 8.4%"
    python tools/quan_ly_van_hanh.py --quay-lai FC-02 --ghi-chu "ban moi du bao cao bat thuong"
    python tools/quan_ly_van_hanh.py --xoa model_03d4f2514b73 model_1dfadf0b1e92 --ghi-chu "mo hinh cu"

Xoa mo hinh: XOA VINH VIEN tep .joblib va .json. Khong cho xoa mo hinh DANG VAN HANH o bat
ky chuc nang nao (phai phe duyet mo hinh khac truoc). Moi lan xoa ghi vao
data/mo_hinh/nhat_ky_xoa.json. Lich su phe duyet van giu ten mo hinh da xoa; nut quay lai
tu bo qua mo hinh khong con tep.
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

GOC = Path(__file__).resolve().parent
THU_MUC_MO_HINH = GOC.parent / "data" / "mo_hinh"
SO_DANG_KY = THU_MUC_MO_HINH / "van_hanh.json"
NHAT_KY_XOA = THU_MUC_MO_HINH / "nhat_ky_xoa.json"

# chuc nang -> mo ta, mau ten tep ung vien
CHUC_NANG = {
    "FC-02": {"ten": "Mô hình nhà máy (bức xạ → công suất), dùng chung cho FC-01 đến FC-04",
              "mau": ["model_*.joblib", "nha_may_gbm_khong_nhiet.joblib"]},
    "HIEU_CHINH_TAM1": {"ten": "Gói hiệu chỉnh bức xạ, tầm 1 ngày (hôm nay, ngày mai)",
                        "mau": ["hieu_chinh_buc_xa_tam1*.joblib"]},
    "HIEU_CHINH_TAM2": {"ten": "Gói hiệu chỉnh bức xạ, tầm từ 2 ngày trở lên",
                        "mau": ["hieu_chinh_buc_xa_tam2*.joblib"]},
}


def _bay_gio():
    return datetime.now(timezone.utc).isoformat()


def doc():
    if SO_DANG_KY.exists():
        try:
            return json.loads(SO_DANG_KY.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {}


def _ghi(sd):
    THU_MUC_MO_HINH.mkdir(parents=True, exist_ok=True)
    tam = SO_DANG_KY.with_suffix(".tmp")
    tam.write_text(json.dumps(sd, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    tam.replace(SO_DANG_KY)              # ghi nguyen tu: khong bao gio de lai tep do dang


def _kiem_chuc_nang(cn):
    if cn not in CHUC_NANG:
        raise ValueError(f"Chuc nang khong hop le: {cn}. Chon mot trong {list(CHUC_NANG)}")


def _duong(model_id):
    ten = Path(str(model_id)).stem
    p = (THU_MUC_MO_HINH / f"{ten}.joblib").resolve()
    if p.parent != THU_MUC_MO_HINH.resolve() or not p.is_file():
        raise ValueError(f"Khong tim thay mo hinh '{model_id}' trong {THU_MUC_MO_HINH}")
    return p


def _meta(model_id):
    try:
        return json.loads(_duong(model_id).with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _dat_trang_thai(model_id, trang_thai, cn):
    """Ghi trang thai van hanh vao sidecar .json cua mo hinh (khong dong vao tep .joblib)."""
    try:
        p = _duong(model_id).with_suffix(".json")
    except ValueError:
        return
    m = {}
    if p.exists():
        try:
            m = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            m = {}
    m["trang_thai_van_hanh"] = trang_thai
    m["chuc_nang_van_hanh"] = cn
    m["cap_nhat_trang_thai_luc"] = _bay_gio()
    p.write_text(json.dumps(m, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def _kiem_phu_hop(cn, model_id):
    """Chan phe duyet nham loai: goi hieu chinh cho FC-02, mo hinh co nhiet do tam pin..."""
    ten = Path(str(model_id)).stem
    m = _meta(model_id)
    if cn == "FC-02":
        if ten.startswith("hieu_chinh_buc_xa"):
            raise ValueError("Day la goi hieu chinh buc xa, khong phai mo hinh nha may.")
        if "t_panel_c" in (m.get("bien_dau_vao") or []):
            raise ValueError("Mo hinh nay dung nhiet do tam pin -- ngay mai khong co bien nay.")
    else:
        tam = 1 if cn.endswith("1") else 2
        if not ten.startswith(f"hieu_chinh_buc_xa_tam{tam}"):
            raise ValueError(f"Chuc nang {cn} chi nhan goi hieu_chinh_buc_xa_tam{tam}*.")
    return m


def dang_dung(cn):
    """model_id dang van hanh cua chuc nang, hoac None neu chua phe duyet gi."""
    _kiem_chuc_nang(cn)
    d = doc().get(cn, {}).get("dang_dung")
    if not d:
        return None
    try:
        _duong(d["model_id"])
    except ValueError:
        return None                      # tep da bi xoa -- coi nhu chua co
    return d["model_id"]


def phe_duyet(cn, model_id, ghi_chu="", nguoi="admin"):
    _kiem_chuc_nang(cn)
    model_id = Path(str(model_id)).stem
    _duong(model_id)
    m = _kiem_phu_hop(cn, model_id)
    sd = doc()
    muc = sd.setdefault(cn, {"dang_dung": None, "lich_su": []})
    truoc = (muc.get("dang_dung") or {}).get("model_id")
    if truoc == model_id:
        raise ValueError(f"'{model_id}' dang van hanh roi.")
    luc = _bay_gio()
    muc["dang_dung"] = {"model_id": model_id, "phe_duyet_luc": luc, "nguoi": nguoi,
                        "ghi_chu": ghi_chu,
                        "ten": m.get("ten_mo_hinh"),
                        "danh_gia": m.get("danh_gia_goc_truot")
                        or (m.get("sieu_du_lieu") or {}).get("danh_gia_goc_truot")}
    muc["lich_su"].append({"hanh_dong": "phe_duyet", "model_id": model_id, "truoc_do": truoc,
                           "luc": luc, "nguoi": nguoi, "ghi_chu": ghi_chu})
    _ghi(sd)
    _dat_trang_thai(model_id, "DANG_VAN_HANH", cn)
    if truoc:
        _dat_trang_thai(truoc, "DA_THAY_THE", cn)
    return muc["dang_dung"]


def quay_lai(cn, ghi_chu="", nguoi="admin"):
    """Quay lai mo hinh da van hanh NGAY TRUOC mo hinh hien tai."""
    _kiem_chuc_nang(cn)
    sd = doc()
    muc = sd.get(cn) or {}
    hien = (muc.get("dang_dung") or {}).get("model_id")
    if not hien:
        raise ValueError(f"{cn} chua co mo hinh nao dang van hanh.")
    # chuoi cac mo hinh da tung van hanh, theo thu tu thoi gian, bo trung lien tiep
    chuoi = []
    for h in muc.get("lich_su", []):
        if h["hanh_dong"] in ("phe_duyet", "quay_lai") and (not chuoi or chuoi[-1] != h["model_id"]):
            chuoi.append(h["model_id"])
    ung_vien = [x for x in reversed(chuoi) if x != hien]
    dich = None
    for x in ung_vien:
        try:
            _duong(x)
            dich = x
            break
        except ValueError:
            continue
    if not dich:
        raise ValueError("Khong con ban nao truoc do de quay lai (hoac tep da bi xoa).")
    m = _meta(dich)
    luc = _bay_gio()
    muc["dang_dung"] = {"model_id": dich, "phe_duyet_luc": luc, "nguoi": nguoi,
                        "ghi_chu": f"QUAY LAI tu {hien}. {ghi_chu}".strip(),
                        "ten": m.get("ten_mo_hinh"),
                        "danh_gia": m.get("danh_gia_goc_truot")
                        or (m.get("sieu_du_lieu") or {}).get("danh_gia_goc_truot")}
    muc["lich_su"].append({"hanh_dong": "quay_lai", "model_id": dich, "truoc_do": hien,
                           "luc": luc, "nguoi": nguoi, "ghi_chu": ghi_chu})
    sd[cn] = muc
    _ghi(sd)
    _dat_trang_thai(dich, "DANG_VAN_HANH", cn)
    _dat_trang_thai(hien, "DA_THAY_THE", cn)
    return muc["dang_dung"]


def ung_vien(cn):
    """Cac tep co the phe duyet cho chuc nang, moi nhat truoc, kem tom tat danh gia."""
    _kiem_chuc_nang(cn)
    tep = set()
    for mau in CHUC_NANG[cn]["mau"]:
        tep |= set(THU_MUC_MO_HINH.glob(mau))
    ra = []
    for p in sorted(tep, key=lambda x: x.stat().st_mtime, reverse=True):
        m = {}
        try:
            m = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        if cn == "FC-02" and "t_panel_c" in (m.get("bien_dau_vao") or []):
            continue
        sdl = m.get("sieu_du_lieu") or {}
        ra.append({
            "model_id": p.stem,
            "ten": m.get("ten_mo_hinh") or p.stem,
            "huan_luyen_luc": m.get("huan_luyen_luc") or sdl.get("huan_luyen_luc"),
            "pham_vi": m.get("pham_vi") or m.get("pham_vi_du_lieu") or sdl.get("pham_vi"),
            "danh_gia": m.get("danh_gia_goc_truot") or sdl.get("danh_gia_goc_truot"),
            "trang_thai_van_hanh": m.get("trang_thai_van_hanh", "CHUA_PHE_DUYET"),
        })
    return ra


def xoa(model_id, ly_do="", nguoi="admin"):
    """XOA VINH VIEN mot mo hinh (tep .joblib va .json). Tra ve danh sach tep da xoa."""
    model_id = Path(str(model_id)).stem
    p = _duong(model_id)                     # kiem tep ton tai va nam dung thu muc
    if p.name == SO_DANG_KY.name or p.suffix != ".joblib":
        raise ValueError("Khong phai tep mo hinh.")
    dang = [cn for cn in CHUC_NANG if dang_dung(cn) == model_id]
    if dang:
        raise ValueError(f"'{model_id}' DANG VAN HANH cho {', '.join(dang)}. "
                         f"Phe duyet mo hinh khac cho chuc nang do truoc, roi moi xoa.")
    m = _meta(model_id)
    da_xoa = []
    for f in (p, p.with_suffix(".json")):
        if f.exists():
            f.unlink()
            da_xoa.append(f.name)
    nk = []
    if NHAT_KY_XOA.exists():
        try:
            nk = json.loads(NHAT_KY_XOA.read_text(encoding="utf-8"))
        except ValueError:
            nk = []
    nk.append({"model_id": model_id, "ten": m.get("ten_mo_hinh"), "luc": _bay_gio(),
               "nguoi": nguoi, "ly_do": ly_do, "tep": da_xoa,
               "pham_vi": m.get("pham_vi") or m.get("pham_vi_du_lieu"),
               "huan_luyen_luc": m.get("huan_luyen_luc")})
    NHAT_KY_XOA.write_text(json.dumps(nk, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return da_xoa


def tong_quan():
    sd = doc()
    return {cn: {"mo_ta": v["ten"],
                 "dang_dung": (sd.get(cn) or {}).get("dang_dung"),
                 "lich_su": list(reversed((sd.get(cn) or {}).get("lich_su", [])))[:20],
                 "ung_vien": ung_vien(cn)}
            for cn, v in CHUC_NANG.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xem", action="store_true")
    ap.add_argument("--phe-duyet", nargs=2, metavar=("CHUC_NANG", "MODEL_ID"))
    ap.add_argument("--quay-lai", metavar="CHUC_NANG")
    ap.add_argument("--xoa", nargs="+", metavar="MODEL_ID", help="XOA VINH VIEN cac mo hinh nay")
    ap.add_argument("--ghi-chu", default="")
    a = ap.parse_args()
    if a.phe_duyet:
        print(phe_duyet(a.phe_duyet[0], a.phe_duyet[1], a.ghi_chu))
    elif a.quay_lai:
        print(quay_lai(a.quay_lai, a.ghi_chu))
    elif a.xoa:
        for mid in a.xoa:
            try:
                print(f"DA XOA {mid}: {', '.join(xoa(mid, a.ghi_chu))}")
            except ValueError as e:
                print(f"KHONG XOA {mid}: {e}")
    tq = tong_quan()
    for cn, v in tq.items():
        d = v["dang_dung"]
        print(f"\n{cn}  ({v['mo_ta']})")
        print(f"  dang van hanh: {d['model_id'] + '  tu ' + d['phe_duyet_luc'][:16] if d else 'CHUA PHE DUYET'}")
        for u in v["ung_vien"][:5]:
            print(f"    ung vien: {u['model_id']:40} {u['trang_thai_van_hanh']}")


if __name__ == "__main__":
    main()
