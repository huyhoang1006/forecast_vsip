"""
chay.py -- MOT LENH DUY NHAT de chay he thong du bao VSIP:

    python chay.py

Lan dau tu tao moi truong .venv va cai thu vien (can internet), cac lan sau vao thang.
Chuong trinh hoi mat khau may chu SQL Server (go vao khong hien chu, khong luu ra dau ca),
roi mo trang web http://127.0.0.1:6002 va tu doc so lieu, tu hoc lai khi co ngay moi.

    python chay.py --kiem-tra        chi thu ket noi may chu va dem so ngay, khong mo web
    python chay.py --khong-may-chu   mo web voi so lieu da co, khong doc may chu

Chay tu dong khong co nguoi go mat khau: dat bien moi truong VSIP_MAT_KHAU.
"""

import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path

GOC = Path(__file__).resolve().parent
VENV = GOC / ".venv"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def chuan_bi_moi_truong():
    """Tao .venv va cai thu vien khi can, roi chay lai chinh tep nay bang Python trong .venv."""
    if sys.version_info < (3, 10):
        sys.exit("Can Python 3.10 tro len. Ban dang dung " + sys.version.split()[0])
    dau = VENV / "da_cai.txt"
    ma = hashlib.sha256((GOC / "requirements.txt").read_bytes()).hexdigest()
    if not PY.exists():
        print("Lan dau chay: tao moi truong Python rieng...")
        subprocess.check_call([sys.executable, "-m", "venv", str(VENV)])
    if not dau.exists() or dau.read_text() != ma:
        print("Cai thu vien, mat vai phut...")
        try:
            subprocess.check_call([str(PY), "-m", "pip", "install", "--disable-pip-version-check",
                                   "-q", "-r", str(GOC / "requirements.txt")])
        except subprocess.CalledProcessError:
            sys.exit("\nKhong cai duoc thu vien. May nay co the khong vao duoc internet (pypi.org).")
        dau.write_text(ma)
    try:
        sys.exit(subprocess.call([str(PY), str(GOC / "chay.py"), *sys.argv[1:]],
                                 env={**os.environ, "VSIP_TRONG_VENV": "1", "PYTHONUTF8": "1"}))
    except KeyboardInterrupt:
        sys.exit(0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kiem-tra", action="store_true")
    ap.add_argument("--khong-may-chu", action="store_true")
    a = ap.parse_args()
    if os.environ.get("VSIP_TRONG_VENV") != "1":
        chuan_bi_moi_truong()

    sys.path[:0] = [str(GOC / "tools"), str(GOC / "web")]
    import cau_hinh as CH
    import doc_may_chu as MC

    if not a.khong_may_chu and not CH.MC.get("dang_nhap_windows"):
        import getpass
        MC.MAT_KHAU = os.environ.get("VSIP_MAT_KHAU") or getpass.getpass(
            f"Mat khau cua '{CH.MC['tai_khoan']}' tren {CH.MC['dia_chi']} (go vao khong hien chu): ")
    ket_noi = False
    if not a.khong_may_chu:
        print(f"Dang thu ket noi {CH.MC['dia_chi']} ...")
        try:
            ds = MC.liet_ke()
            ket_noi = True
            print(f"  Ket noi duoc. May chu dang giu {len(ds)} ngay"
                  + (f": {ds[0]} -> {ds[-1]}" if ds else "") + ".")
        except Exception as e:                       # noqa: BLE001
            print(f"  KHONG ket noi duoc. Kiem tra mang, tai khoan, mat khau.\n  {str(e)[:300]}")
    if a.kiem_tra:
        sys.exit(0 if ket_noi else 1)
    if not ket_noi and not a.khong_may_chu:
        print("  Van mo trang web; chuong trinh se tu thu lai.")

    import app
    app.mo_web(tu_dong=not a.khong_may_chu)


if __name__ == "__main__":
    main()
