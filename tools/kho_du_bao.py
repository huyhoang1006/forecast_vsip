"""
kho_du_bao.py
Kho SQLite chung cho MOI ket qua du bao: data/du_bao.sqlite3 (FR-10).

    lan_du_bao     moi lan du bao mot dong: chuc nang, luc phat hanh, mo hinh, che do, ket qua day du
    diem_du_bao    moi moc thoi gian mot dong: cong suat, san luong, buc xa du bao; va SO DO THAT
                   duoc ghep vao sau, khi may chu co so lieu cua moc do
    lich_chay      moi luot chay theo lich: trang thai, so lan thu, loi (FR-09)

Ket qua da du bao KHONG BAO GIO bi sua hay ghi de; chi hai cot so do that duoc dien them.
Thoi gian luu theo gio quoc te (UTC), hien thi theo gio Viet Nam (UTC+7).
"""

import json
import sqlite3
import uuid
from contextlib import contextmanager

import numpy as np
import pandas as pd

import cau_hinh as CH
import huan_luyen_mo_hinh as H
import lam_sach_du_lieu as LS

KHO = CH.GOC / "data" / "du_bao.sqlite3"
VN = pd.Timedelta(hours=7)
DANG = "%Y-%m-%d %H:%M:%S"


@contextmanager
def mo():
    KHO.parent.mkdir(parents=True, exist_ok=True)
    k = sqlite3.connect(KHO, timeout=30)
    k.row_factory = sqlite3.Row
    k.execute("PRAGMA foreign_keys=ON")
    try:
        with k:
            yield k
    finally:
        k.close()


def khoi_tao():
    with mo() as k:
        k.executescript("""
        CREATE TABLE IF NOT EXISTS lan_du_bao(
            id TEXT PRIMARY KEY, khoa TEXT UNIQUE, chuc_nang TEXT NOT NULL, phat_hanh_utc TEXT NOT NULL,
            cach_chay TEXT NOT NULL, che_do TEXT NOT NULL, model_id TEXT, ten_mo_hinh TEXT,
            buoc_phut INTEGER NOT NULL, cap_ac_mw REAL, ket_qua TEXT);
        CREATE INDEX IF NOT EXISTS ix_lan ON lan_du_bao(phat_hanh_utc);
        CREATE TABLE IF NOT EXISTS diem_du_bao(
            lan_id TEXT NOT NULL REFERENCES lan_du_bao(id), moc_utc TEXT NOT NULL,
            cong_suat_mw REAL, san_luong_mwh REAL, buc_xa_wm2 REAL,
            thuc_te_mw REAL, thuc_te_mwh REAL, ban_ngay INTEGER, sach INTEGER,
            PRIMARY KEY(lan_id, moc_utc)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS ix_cho_so_do ON diem_du_bao(moc_utc) WHERE thuc_te_mw IS NULL;
        CREATE TABLE IF NOT EXISTS lich_chay(
            khoa TEXT PRIMARY KEY, chuc_nang TEXT, den_han TEXT, trang_thai TEXT, so_lan_thu INTEGER,
            bat_dau TEXT, ket_thuc TEXT, loi TEXT);
        """)


def _utc_nay():
    return pd.Timestamp.now("UTC").tz_localize(None)


def luu(chuc_nang, diem, model_id, ten_mo_hinh, che_do, cach_chay, buoc_phut, ket_qua=None,
        khoa=None, lan_id=None):
    """diem: danh sach (moc gio Viet Nam, cong suat MW, buc xa W/m2). Trung khoa thi bo qua, tra None."""
    lan_id = lan_id or uuid.uuid4().hex[:12]
    with mo() as k:
        r = k.execute("INSERT OR IGNORE INTO lan_du_bao VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (lan_id, khoa, chuc_nang, _utc_nay().strftime(DANG), cach_chay, che_do, model_id,
                       ten_mo_hinh, buoc_phut, H.CAP_AC,
                       json.dumps(ket_qua, ensure_ascii=False, default=str) if ket_qua else None))
        if r.rowcount == 0:
            return None
        k.executemany("INSERT INTO diem_du_bao(lan_id, moc_utc, cong_suat_mw, san_luong_mwh, buc_xa_wm2) "
                      "VALUES(?,?,?,?,?)",
                      [(lan_id, (pd.Timestamp(t) - VN).strftime(DANG), p, p * buoc_phut / 60, g)
                       for t, p, g in diem])
    return lan_id


def luu_ket_qua(kq, cach_chay, khoa=None, lan_id=None):
    """Luu ket qua cua du_bao_tuong_lai() (FC-02, FC-03, FC-04 hoac tuy chon)."""
    diem = [(f"{n['ngay']} {d[0]}", d[1], d[2]) for n in kq["ngay"] for d in n["diem"]]
    mh = kq.get("mo_hinh") or {}
    return luu(kq.get("chuc_nang") or "TUY-CHON", diem, str(mh.get("tep") or "").replace(".joblib", ""),
               mh.get("ten_mo_hinh"), kq["che_do"], cach_chay, kq["buoc_phut"], kq, khoa, lan_id)


# ---------------------------------------------------------------- ghep so do that
def ghep_thuc_te():
    """Dien so do that vao cac diem da xay ra. Tra ve so diem vua ghep.

    Buoc 15 phut: so do dung tai moc. Buoc 30 phut: trung binh hai moc 15 phut, giong het cach
    du bao duoc gop. Thieu so do thi de trong va lan sau thu lai, khong gan 0.
    """
    if not LS.BO_SACH.exists():
        return 0
    o = pd.read_parquet(LS.BO_SACH, columns=["p_ac_mw", "e_ac_mwh", "sol_elev", "sach"]).sort_index()
    if o.empty:
        return 0
    o.index = o.index - VN
    with mo() as k:
        cho = k.execute("""SELECT d.lan_id, d.moc_utc, l.buoc_phut FROM diem_du_bao d
                           JOIN lan_du_bao l ON l.id = d.lan_id
                           WHERE d.thuc_te_mw IS NULL AND d.moc_utc BETWEEN ? AND ?""",
                        (o.index.min().strftime(DANG), o.index.max().strftime(DANG))).fetchall()
    if not cho:
        return 0
    c = pd.DataFrame([tuple(r) for r in cho], columns=["lan_id", "moc_utc", "buoc"])
    ts = pd.DatetimeIndex(pd.to_datetime(c["moc_utc"]))
    a = o.reindex(ts).reset_index(drop=True)
    b = o.reindex(ts + pd.Timedelta(minutes=15)).reset_index(drop=True)
    nua = c["buoc"] == 30
    p = a["p_ac_mw"].where(~nua, (a["p_ac_mw"] + b["p_ac_mw"]) / 2)
    e = a["e_ac_mwh"].where(~nua, a["e_ac_mwh"] + b["e_ac_mwh"])
    sach = a["sach"].eq(True) & (~nua | b["sach"].eq(True))
    ngay = (a["sol_elev"] > H.NGUONG_ELEV_NGAY).astype(int)
    # cho tron khoang cua diem do roi moi ghep, neu khong san luong se thieu
    tron = (ts + pd.to_timedelta(c["buoc"].values, unit="min")) <= o.index.max()
    co = p.notna() & tron
    dong = [(float(p[i]), None if pd.isna(e[i]) else float(e[i]), int(ngay[i]), int(sach[i]),
             c.at[i, "lan_id"], c.at[i, "moc_utc"]) for i in np.flatnonzero(co)]
    with mo() as k:
        k.executemany("""UPDATE diem_du_bao SET thuc_te_mw=?, thuc_te_mwh=?, ban_ngay=?, sach=?
                         WHERE lan_id=? AND moc_utc=? AND thuc_te_mw IS NULL""", dong)
    return len(dong)


# ---------------------------------------------------------------- tra cuu
def _loc(chuc_nang=None, tu=None, den=None, che_do=None):
    """tu, den: ngay phat hanh theo gio Viet Nam, dang YYYY-MM-DD."""
    dk, ts = ["1=1"], []
    if chuc_nang:
        dk.append("l.chuc_nang=?"); ts.append(chuc_nang)
    if che_do:
        dk.append("l.che_do=?"); ts.append(che_do)
    if tu:
        dk.append("l.phat_hanh_utc>=?"); ts.append((pd.Timestamp(tu) - VN).strftime(DANG))
    if den:
        dk.append("l.phat_hanh_utc<?"); ts.append((pd.Timestamp(den) + pd.Timedelta(days=1) - VN).strftime(DANG))
    return " AND ".join(dk), ts


# Chi cham diem ban ngay, so do sach, va moc nam SAU luc phat hanh (moc da qua khong con la du bao).
CHAM = "d.thuc_te_mw IS NOT NULL AND d.ban_ngay=1 AND d.sach=1 AND d.moc_utc>l.phat_hanh_utc"


def _chi_so(g):
    cs = H.tinh_chi_so(g["thuc_te_mw"].values, g["cong_suat_mw"].values)
    return {k: (None if isinstance(v, float) and not np.isfinite(v) else v) for k, v in cs.items()}


def danh_sach(gioi_han=200, **loc):
    """Cac lan du bao moi nhat kem sai so tung lan, va sai so gop theo tung chuc nang."""
    dk, ts = _loc(**loc)
    with mo() as k:
        lan = [dict(r) for r in k.execute(f"""
            SELECT l.id, l.chuc_nang, l.phat_hanh_utc, l.cach_chay, l.che_do, l.model_id, l.ten_mo_hinh,
                   l.buoc_phut, l.ket_qua IS NOT NULL AS co_ket_qua, COUNT(*) AS so_diem,
                   COUNT(d.thuc_te_mw) AS so_diem_co_do, SUM(d.san_luong_mwh) AS san_luong_mwh,
                   MIN(d.moc_utc) AS tu_utc, MAX(d.moc_utc) AS den_utc
            FROM lan_du_bao l JOIN diem_du_bao d ON d.lan_id=l.id WHERE {dk}
            GROUP BY l.id ORDER BY l.phat_hanh_utc DESC LIMIT ?""", (*ts, gioi_han))]
        tong_lan = k.execute(f"SELECT COUNT(*) FROM lan_du_bao l WHERE {dk}", ts).fetchone()[0]
        c = pd.DataFrame([tuple(r) for r in k.execute(f"""
            SELECT l.id, l.chuc_nang, l.che_do, d.cong_suat_mw, d.thuc_te_mw FROM diem_du_bao d
            JOIN lan_du_bao l ON l.id=d.lan_id WHERE {dk} AND {CHAM}""", ts)],
            columns=["id", "chuc_nang", "che_do", "cong_suat_mw", "thuc_te_mw"])
    theo_lan = {i: _chi_so(g) for i, g in c.groupby("id")}
    for r in lan:
        r["chi_so"] = theo_lan.get(r["id"])
        for a in ("phat_hanh", "tu", "den"):
            r[a] = str(pd.Timestamp(r.pop(a + "_utc")) + VN)
    tong = [{"chuc_nang": cn, "che_do": cd, "so_lan": int(g["id"].nunique()), **_chi_so(g)}
            for (cn, cd), g in c.groupby(["chuc_nang", "che_do"])]
    return {"lan": lan, "tong_lan": tong_lan, "tong_hop": tong}


def mot_lan(lan_id):
    with mo() as k:
        l = k.execute("SELECT * FROM lan_du_bao WHERE id=?", (lan_id,)).fetchone()
        if not l:
            return None
        d = [dict(r) for r in k.execute("SELECT * FROM diem_du_bao WHERE lan_id=? ORDER BY moc_utc", (lan_id,))]
    l = dict(l)
    l["ket_qua"] = json.loads(l["ket_qua"]) if l["ket_qua"] else None
    l["phat_hanh"] = str(pd.Timestamp(l["phat_hanh_utc"]) + VN)
    for r in d:
        r.pop("lan_id")
        r["moc"] = str(pd.Timestamp(r["moc_utc"]) + VN)
    l["diem"] = d
    return l


def bang_xuat(**loc):
    dk, ts = _loc(**loc)
    with mo() as k:
        b = pd.read_sql(f"""
            SELECT l.id AS ma_lan, l.chuc_nang, l.phat_hanh_utc, l.cach_chay, l.che_do, l.ten_mo_hinh, l.model_id,
                   d.moc_utc, d.cong_suat_mw AS du_bao_mw, d.san_luong_mwh AS du_bao_mwh, d.buc_xa_wm2,
                   d.thuc_te_mw, d.thuc_te_mwh, d.ban_ngay, d.sach
            FROM diem_du_bao d JOIN lan_du_bao l ON l.id=d.lan_id WHERE {dk}
            ORDER BY l.phat_hanh_utc, d.moc_utc""", k, params=ts)
    for a in ("phat_hanh", "moc"):
        b.insert(list(b.columns).index(a + "_utc"), a + "_gio_viet_nam", pd.to_datetime(b[a + "_utc"]) + VN)
    return b


# ---------------------------------------------------------------- lich chay
def lich_cu(khoa):
    with mo() as k:
        r = k.execute("SELECT * FROM lich_chay WHERE khoa=?", (khoa,)).fetchone()
        return dict(r) if r else None


def lich_ghi(khoa, chuc_nang, den_han, trang_thai, so_lan_thu, bat_dau, ket_thuc=None, loi=None):
    with mo() as k:
        k.execute("INSERT OR REPLACE INTO lich_chay VALUES(?,?,?,?,?,?,?,?)",
                  (khoa, chuc_nang, str(den_han), trang_thai, so_lan_thu, str(bat_dau),
                   str(ket_thuc) if ket_thuc else None, loi))


def lich_gan_day(n=30):
    with mo() as k:
        # luot dang chay ma chuong trinh bi tat giua chung thi se duoc chay lai o vong sau
        return [dict(r) for r in k.execute("SELECT * FROM lich_chay ORDER BY den_han DESC LIMIT ?", (n,))]
