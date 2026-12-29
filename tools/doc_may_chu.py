"""
doc_may_chu.py
Doc so lieu tu SQL Server cua nha may. May chu tao MOI NGAY mot co so du lieu ETArcYYYYMMDD.
CHI DOC, khong bao gio ghi hay xoa gi tai nguon (FR-02).

Moi lan doc:
  - liet ke cac co so du lieu ETArc, bo qua ngay da doc XONG (so ghi chep nhat_ky_doc.sqlite3)
  - ngay da ket thuc  -> doc, ghi XONG
  - ngay hom nay      -> DANG_GHI, lan sau chi doc TIEP tu moc da doc (checkpoint)
  - khong mo duoc     -> LOI, lan sau thu lai, khong lam dung cac ngay khac

Ket qua: data/1phut/ETArcYYYYMMDD.parquet, moi dong mot phut (gio UTC), moi cot mot diem do.
"""

import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import pandas as pd

import cau_hinh as CH

MAU_TEN = re.compile(r"ETArc(\d{8})")
THU_MUC_1P = CH.GOC / "data" / "1phut"
SO_GHI = CH.GOC / "data" / "nhat_ky_doc.sqlite3"
CHO_THEM = timedelta(minutes=30)          # sau 0 gio UTC doi them roi moi coi ngay cu la xong
MAT_KHAU = None                           # chi nam trong bo nho, khong ghi ra dau ca

# AtTime la gio UTC. (PtQuality & 192) = 192 la chat luong tot. Lam tron ve phut gan nhat.
_PHUT = "DATEADD(MINUTE, DATEDIFF(MINUTE, 0, DATEADD(SECOND, 30, h.AtTime)), 0)"


# ---------------------------------------------------------------- ket noi
def _tach_dia_chi(dc):
    m = re.fullmatch(r"([^,\\]+)(?:,(\d+))?", dc.strip())
    return (m.group(1), int(m.group(2) or 1433)) if m else (dc, None)


def ket_noi(ten_db):
    """Dung ODBC Driver cua Microsoft neu may co; khong co thi dung pymssql (khong can cai them)."""
    dc, windows, tk = CH.MC["dia_chi"], CH.MC.get("dang_nhap_windows"), CH.MC.get("tai_khoan")
    if not windows and not MAT_KHAU:
        raise RuntimeError("Chua co mat khau may chu.")
    try:
        import pyodbc
        ds = [d for d in pyodbc.drivers() if re.fullmatch(r"ODBC Driver \d+ for SQL Server", d)]
    except ImportError:
        ds = []
    if ds:
        def boc(x):
            return "{" + x.replace("}", "}}") + "}"
        tdk = max(ds, key=lambda d: int(re.search(r"\d+", d).group()))
        dn = "Trusted_Connection=yes;" if windows else f"UID={boc(tk)};PWD={boc(MAT_KHAU)};"
        kn = pyodbc.connect(f"DRIVER={{{tdk}}};SERVER={dc};DATABASE={ten_db};{dn}"
                            "TrustServerCertificate=yes;ApplicationIntent=ReadOnly;", timeout=10)
        kn.timeout = 600
    else:
        if windows:
            raise RuntimeError("Dang nhap Windows can cai 'ODBC Driver 18 for SQL Server'.")
        import pymssql
        may, cong = _tach_dia_chi(dc)
        kn = pymssql.connect(server=may, port=str(cong or 1433), user=tk, password=MAT_KHAU,
                             database=ten_db, login_timeout=10, timeout=600)
    # khong giu khoa, de khong can tro phan mem dang ghi so lieu vao may chu
    c = kn.cursor()
    c.execute("SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED")
    return kn


def _hoi(ten_db, cau):
    kn = ket_noi(ten_db)
    try:
        c = kn.cursor()
        c.execute(cau)
        return [tuple(r) for r in c.fetchall()]
    finally:
        kn.close()


def liet_ke():
    return sorted(r[0] for r in _hoi("master", "SELECT name FROM sys.databases") if MAU_TEN.fullmatch(r[0]))


def _chuoi(s):
    return "'" + str(s).replace("'", "''") + "'"


def doc_1_phut(ten_db, tu=None):
    """Trung binh tung phut cua moi diem do can dung. tu: chi doc tu moc nay (gio UTC)."""
    cs, bx = CH.DD["cong_suat"], ", ".join(_chuoi(x) for x in CH.DD["buc_xa"])
    loc = f" AND h.AtTime >= '{pd.Timestamp(tu):%Y%m%d %H:%M:%S}'" if tu is not None else ""
    r = _hoi(ten_db, f"""
        SELECT {_PHUT} AS phut, t.DCSTag, AVG(CAST(h.FlValue AS float))
        FROM dbo.HistoryTags AS h JOIN dbo.Tags AS t ON t.TAGID = h.TAGID
        WHERE (h.PtQuality & 192) = 192{loc}
          AND ((t.ComponentName LIKE {_chuoi(cs['thiet_bi_giong'])} AND t.VarName = {_chuoi(cs['dai_luong'])})
               OR t.DCSTag IN ({bx}))
        GROUP BY {_PHUT}, t.DCSTag""")
    d = pd.DataFrame(r, columns=["phut_utc", "diem_do", "gia_tri"])
    d["phut_utc"] = pd.to_datetime(d["phut_utc"])
    return d.pivot_table(index="phut_utc", columns="diem_do", values="gia_tri", aggfunc="mean").sort_index()


# ---------------------------------------------------------------- so ghi chep
def mo_so():
    SO_GHI.parent.mkdir(parents=True, exist_ok=True)
    k = sqlite3.connect(SO_GHI, timeout=30)
    k.execute("""CREATE TABLE IF NOT EXISTS nhat_ky_doc(ten_db TEXT PRIMARY KEY, trang_thai TEXT NOT NULL,
                 so_phut INTEGER, den_moc_utc TEXT, luc_doc TEXT, loi TEXT)""")
    return k


def xem_so():
    k = mo_so()
    try:
        k.row_factory = sqlite3.Row
        return [dict(r) for r in k.execute("SELECT * FROM nhat_ky_doc ORDER BY ten_db")]
    finally:
        k.close()


def ngay_da_xong(ten_db, bay_gio=None):
    dau = datetime.strptime(MAU_TEN.fullmatch(ten_db).group(1), "%Y%m%d").replace(tzinfo=timezone.utc)
    return (bay_gio or datetime.now(timezone.utc)) >= dau + timedelta(days=1) + CHO_THEM


def ghi_an_toan(d, duong):
    """Ghi tep tam roi doi ten: khong bao gio de lai tep do dang. Windows co the dang doc tep cu."""
    duong.parent.mkdir(parents=True, exist_ok=True)
    tam = duong.with_name(duong.name + ".tmp")
    d.to_parquet(tam)
    for lan in range(10):
        try:
            os.replace(tam, duong)
            return
        except PermissionError:
            if lan == 9:
                raise
            time.sleep(1)


def doc_phan_moi(ghi_log=print, dung=lambda: False):
    """Tra ve {so_db, doc_duoc: [...], xong_moi: [...], loi: {...}}."""
    tat_ca = liet_ke()
    so = {r["ten_db"]: r for r in xem_so()}
    can = [t for t in tat_ca if so.get(t, {}).get("trang_thai") != "XONG"
           or not (THU_MUC_1P / f"{t}.parquet").exists()]
    ghi_log(f"May chu co {len(tat_ca)} co so du lieu ETArc, can doc {len(can)}.")
    kq = {"so_db": len(tat_ca), "doc_duoc": [], "xong_moi": [], "loi": {}}
    k = mo_so()
    try:
        for t in can:
            if dung():
                break
            tep = THU_MUC_1P / f"{t}.parquet"
            try:
                # xet truoc khi doc: neu ngay ket thuc giua luc doc thi lan sau van doc tiep cho du
                tt = "XONG" if ngay_da_xong(t) else "DANG_GHI"
                cu = pd.read_parquet(tep) if tep.exists() else None
                tu = cu.index.max() - pd.Timedelta(minutes=5) if cu is not None and len(cu) else None
                d = doc_1_phut(t, tu)
                if cu is not None and len(cu):
                    # phut dau tien cua lan doc nay co the thieu mau -> giu ban cu
                    d = d[d.index > tu + pd.Timedelta(minutes=1)]
                    d = pd.concat([cu[~cu.index.isin(d.index)], d]).sort_index()
                if d.empty:
                    raise ValueError("chua co so lieu nao dung duoc")
                ghi_an_toan(d, tep)
                with k:
                    k.execute("INSERT OR REPLACE INTO nhat_ky_doc VALUES(?,?,?,?,?,NULL)",
                              (t, tt, len(d), str(d.index.max()), datetime.now().isoformat(timespec="seconds")))
                kq["doc_duoc"].append(t)
                if tt == "XONG":
                    kq["xong_moi"].append(t)
                ghi_log(f"  {t}: {tt}, {len(d):,} phut, den {d.index.max()} UTC")
            except Exception as e:                      # noqa: BLE001  mot ngay hong khong lam dung ngay khac
                kq["loi"][t] = str(e)[:300]
                with k:
                    k.execute("""INSERT INTO nhat_ky_doc(ten_db, trang_thai, luc_doc, loi) VALUES(?,'LOI',?,?)
                                 ON CONFLICT(ten_db) DO UPDATE SET trang_thai='LOI', luc_doc=excluded.luc_doc,
                                 loi=excluded.loi""",
                              (t, datetime.now().isoformat(timespec="seconds"), str(e)[:300]))
                ghi_log(f"  {t}: LOI, lan sau thu lai. {e}")
    finally:
        k.close()
    return kq
