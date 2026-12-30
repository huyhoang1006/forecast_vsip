"""
khoa_api.py
Khoa truy cap API, moi ben mot khoa. Chi luu ma bam cua khoa: khoa goc chi hien MOT LAN luc tao,
lam mat thi thu hoi roi tao khoa moi.

    python chay.py --tao-khoa-api "Cong ty A"
    python chay.py --xem-khoa-api
    python chay.py --thu-hoi-khoa-api "Cong ty A"        co hieu luc ngay, khong can chay lai
"""

import hashlib
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime

import cau_hinh as CH

TEP = CH.GOC / "data" / "khoa_api.sqlite3"


@contextmanager
def _mo():
    TEP.parent.mkdir(parents=True, exist_ok=True)
    k = sqlite3.connect(TEP, timeout=30)
    k.row_factory = sqlite3.Row
    try:
        with k:
            k.execute("""CREATE TABLE IF NOT EXISTS khoa(ma_bam TEXT PRIMARY KEY, ten TEXT NOT NULL,
                         dau_khoa TEXT, tao_luc TEXT, thu_hoi_luc TEXT, dung_cuoi TEXT, so_lan INTEGER DEFAULT 0)""")
            yield k
    finally:
        k.close()


def _bam(khoa):
    return hashlib.sha256(khoa.encode("utf-8")).hexdigest()


def _nay():
    return datetime.now().isoformat(timespec="seconds")


def tao(ten):
    ten = str(ten).strip()
    if not ten:
        raise ValueError("Phai dat ten cho ben duoc cap khoa.")
    khoa = "vsip_" + secrets.token_urlsafe(32)
    with _mo() as k:
        if k.execute("SELECT 1 FROM khoa WHERE ten=? AND thu_hoi_luc IS NULL", (ten,)).fetchone():
            raise ValueError(f"'{ten}' dang co khoa. Thu hoi khoa cu truoc, hoac dat ten khac.")
        k.execute("INSERT INTO khoa(ma_bam, ten, dau_khoa, tao_luc) VALUES(?,?,?,?)",
                  (_bam(khoa), ten, khoa[:9], _nay()))
    return khoa


def thu_hoi(ten):
    with _mo() as k:
        return k.execute("UPDATE khoa SET thu_hoi_luc=? WHERE ten=? AND thu_hoi_luc IS NULL",
                         (_nay(), str(ten).strip())).rowcount


def danh_sach():
    with _mo() as k:
        return [dict(r) for r in k.execute(
            "SELECT ten, dau_khoa, tao_luc, thu_hoi_luc, dung_cuoi, so_lan FROM khoa ORDER BY tao_luc")]


def kiem(khoa):
    """Tra ve ten ben dung khoa, hoac None neu khoa sai hay da thu hoi."""
    if not khoa or len(khoa) > 200:
        return None
    with _mo() as k:
        r = k.execute("SELECT ten FROM khoa WHERE ma_bam=? AND thu_hoi_luc IS NULL", (_bam(khoa),)).fetchone()
        if r:
            k.execute("UPDATE khoa SET dung_cuoi=?, so_lan=so_lan+1 WHERE ma_bam=?", (_nay(), _bam(khoa)))
        return r["ten"] if r else None
