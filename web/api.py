"""
api.py
REST API CHI DOC cho cac ben ngoai hien so lieu len trang web cua ho (FR-11).

Chay o CONG RIENG (mac dinh 6003), tach han trang quan ly (6002). Trang quan ly cho phep huan luyen,
phe duyet va xoa mo hinh nen KHONG duoc mo cho ben ngoai; cong 6003 khong co duong nao sua duoc gi.

Moi loi goi phai kem khoa trong tieu de X-API-Key (xem tools/khoa_api.py). Mac dinh chi tra du bao
cua mo hinh DA PHE DUYET (FR-06).
"""

import threading
import time
from collections import defaultdict, deque

import numpy as np
import pandas as pd
from flask import Flask, jsonify, render_template, request

import cau_hinh as CH
import du_bao_tuong_lai as DB
import huan_luyen_mo_hinh as H
import kho_du_bao as KHO
import khoa_api as KHOA
import lam_sach_du_lieu as LS

CAU_HINH = {"bat": True, "cong": 6003, "ten_mien_cho_phep": [], "gioi_han_moi_phut": 60, **CH.C.get("api", {})}
SO_NGAY_TOI_DA = 31
SO_LIEU_CU_SAU_PHUT = 90
FC = {"FC-01": "4 giờ tới, bước 15 phút", "FC-02": "1 ngày tới, bước 15 phút",
      "FC-03": "2 ngày tới, bước 30 phút", "FC-04": "7 ngày tới, bước 30 phút"}

api = Flask("vsip_api", root_path=str(CH.GOC / "web"), static_folder=None)
api.json.ensure_ascii = False
api.json.sort_keys = False

P_FC = ("function", "FC-01, FC-02, FC-03 hoặc FC-04. Mặc định FC-02")
P_THU = ("include_trial", "1: gồm cả dự báo của mô hình chưa được phê duyệt. Mặc định 0")
P_NGAY = [("from", "Từ ngày, dạng YYYY-MM-DD"), ("to", "Đến hết ngày, dạng YYYY-MM-DD")]
TAI_LIEU = [
    ("/api/v1/status", "Hệ thống còn chạy không, số đo mới nhất lúc nào. Không cần khóa", []),
    ("/api/v1/plant", "Tên, tọa độ, công suất lắp đặt của nhà máy", []),
    ("/api/v1/current", "Công suất và bức xạ đo được mới nhất, sản lượng từ đầu ngày", []),
    ("/api/v1/actual", f"Số đo theo thời gian, tối đa {SO_NGAY_TOI_DA} ngày một lần gọi. Mặc định hôm nay",
     [*P_NGAY, ("step", "15, 30 hoặc 60 phút. Mặc định 15")]),
    ("/api/v1/forecast/latest", "Lần dự báo mới nhất của một chức năng", [P_FC, P_THU]),
    ("/api/v1/forecasts", "Danh sách các lần dự báo, mới nhất trước. Lọc theo ngày phát hành",
     [P_FC, *P_NGAY, ("limit", "Tối đa 500. Mặc định 50"), P_THU]),
    ("/api/v1/forecasts/{id}", "Chi tiết một lần dự báo", []),
    ("/api/v1/comparison", "Dự báo đặt cạnh số đo thật. Mỗi mốc lấy lần dự báo gần nhất trước mốc đó. "
     "Mặc định 7 ngày gần đây", [P_FC, *P_NGAY, P_THU]),
    ("/api/v1/accuracy", "Sai số dự báo theo từng chức năng. Mặc định 30 ngày gần đây", [*P_NGAY, P_THU]),
]


class Loi(Exception):
    def __init__(self, ma, noi_dung):
        super().__init__(noi_dung)
        self.ma = ma


# ---------------------------------------------------------------- khoa, gioi han so lan goi, ten mien
_goi, _khoa_goi = defaultdict(deque), threading.Lock()


def _qua_nhieu(ai, gioi_han):
    nay = time.monotonic()
    with _khoa_goi:
        if len(_goi) > 5000:                        # khong de bo nho phinh vi dia chi la
            for k in [k for k, q in _goi.items() if not q or q[-1] < nay - 60]:
                del _goi[k]
        q = _goi[ai]
        while q and q[0] < nay - 60:
            q.popleft()
        if len(q) >= gioi_han:
            return True
        q.append(nay)
        return False


@api.before_request
def _kiem_khoa():
    if request.method == "OPTIONS" or request.path in ("/", "/openapi.json", "/favicon.ico"):
        return None
    gh = int(CAU_HINH["gioi_han_moi_phut"])
    if request.path == "/api/v1/status":
        if _qua_nhieu(("ip", request.remote_addr), gh):
            raise Loi(429, "Gọi quá nhiều. Hãy chờ một phút.")
        return None
    ten = KHOA.kiem(request.headers.get("X-API-Key"))
    if not ten:
        if _qua_nhieu(("sai", request.remote_addr), 20):
            raise Loi(429, "Gọi quá nhiều lần với khóa sai. Hãy chờ một phút.")
        raise Loi(401, "Thiếu khóa, khóa sai hoặc đã bị thu hồi. Gửi khóa trong tiêu đề X-API-Key.")
    if _qua_nhieu(("khoa", ten), gh):
        raise Loi(429, f"Vượt quá {gh} lần gọi mỗi phút.")
    return None


@api.after_request
def _tieu_de(r):
    goc = request.headers.get("Origin")
    if goc and goc in CAU_HINH["ten_mien_cho_phep"]:
        r.headers["Access-Control-Allow-Origin"] = goc
        r.headers["Access-Control-Allow-Headers"] = "X-API-Key"
        r.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
        r.headers["Access-Control-Max-Age"] = "3600"
    r.headers["Vary"] = "Origin"
    r.headers["X-Content-Type-Options"] = "nosniff"
    if request.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    if r.status_code == 429:
        r.headers["Retry-After"] = "60"
    return r


@api.errorhandler(Loi)
def _loi(e):
    return jsonify(error={"code": e.ma, "message": str(e)}), e.ma


@api.errorhandler(404)
def _loi404(_e):
    return jsonify(error={"code": 404, "message": "Không có địa chỉ này. Xem tài liệu ở trang /"}), 404


@api.errorhandler(405)
def _loi405(_e):
    return jsonify(error={"code": 405, "message": "API chỉ cho đọc, chỉ dùng phương thức GET."}), 405


@api.errorhandler(Exception)
def _loi500(e):
    import chay_nen
    chay_nen.log(f"LOI API {request.path}: {e}")        # chi tiet nam o nhat ky, khong tra ra ngoai
    return jsonify(error={"code": 500, "message": "Lỗi trong hệ thống dự báo."}), 500


# ---------------------------------------------------------------- tien ich
def _so(v, n=3):
    return None if v is None or not np.isfinite(v) else round(float(v), n)


def _gio(ts):
    """Gio Viet Nam kem mui gio, vi du 2026-12-30T10:15:00+07:00."""
    return pd.Timestamp(ts).strftime("%Y-%m-%dT%H:%M:%S") + "+07:00"


def _gio_utc(s):
    return _gio(pd.Timestamp(s) + KHO.VN)


def _nay():
    return pd.Timestamp.now("UTC").tz_localize(None) + KHO.VN


def _ngay(ten, mac_dinh):
    s = (request.args.get(ten) or "").strip()
    if not s:
        return mac_dinh
    try:
        return pd.Timestamp(time.strftime("%Y-%m-%d", time.strptime(s, "%Y-%m-%d")))
    except ValueError:
        raise Loi(400, f"'{ten}' phải là ngày dạng YYYY-MM-DD.") from None


def _khoang(so_ngay_mac_dinh, toi_da=SO_NGAY_TOI_DA):
    den = _ngay("to", None)
    tu = _ngay("from", None)
    if den is None:
        hom_nay = _nay().normalize()
        den = hom_nay if tu is None else min(hom_nay, tu + pd.Timedelta(days=toi_da - 1))
        den = max(den, tu) if tu is not None else den
    if tu is None:
        tu = den - pd.Timedelta(days=so_ngay_mac_dinh - 1)
    if tu > den:
        raise Loi(400, "'from' phải trước hoặc bằng 'to'.")
    if (den - tu).days + 1 > toi_da:
        raise Loi(400, f"Mỗi lần gọi tối đa {toi_da} ngày.")
    return tu, den


def _chuc_nang():
    f = (request.args.get("function") or "FC-02").strip().upper()
    if f not in FC:
        raise Loi(400, "'function' phải là FC-01, FC-02, FC-03 hoặc FC-04.")
    return f


def _che_do():
    """Dieu kien SQL: mac dinh chi du bao cua mo hinh da phe duyet."""
    return "" if request.args.get("include_trial") == "1" else " AND l.che_do='van_hanh'"


_dem = {"mtime": None, "bang": None}


def _bang_do():
    if not LS.BO_SACH.exists():
        raise Loi(503, "Chưa có số liệu đo. Hệ thống đang đọc máy chủ, hãy thử lại sau.")
    m = LS.BO_SACH.stat().st_mtime_ns
    if _dem["mtime"] != m:
        o = pd.read_parquet(LS.BO_SACH, columns=["p_ac_mw", "e_ac_mwh", "ghi_wm2"]).sort_index()
        _dem.update(bang=o, mtime=m)
    return _dem["bang"]


def _lan(r):
    return {"id": r["id"], "function": r["chuc_nang"], "issued_at": _gio_utc(r["phat_hanh_utc"]),
            "approved": r["che_do"] == "van_hanh", "model": r["ten_mo_hinh"] or r["model_id"],
            "step_minutes": r["buoc_phut"]}


def _chi_tiet(lan_id):
    l = KHO.mot_lan(lan_id)
    if not l:
        raise Loi(404, "Không tìm thấy lần dự báo này.")
    return {**_lan(l), "points": [{
        "time": _gio_utc(d["moc_utc"]), "power_mw": _so(d["cong_suat_mw"]), "energy_mwh": _so(d["san_luong_mwh"], 4),
        "irradiance_wm2": _so(d["buc_xa_wm2"], 1), "actual_power_mw": _so(d["thuc_te_mw"]),
        "actual_energy_mwh": _so(d["thuc_te_mwh"], 4)} for d in l["diem"]]}


# ---------------------------------------------------------------- cac duong
@api.get("/api/v1/status")
def status():
    try:
        s = _bang_do()["p_ac_mw"].last_valid_index()
    except Loi:
        s = None
    tre = None if s is None else int((_nay() - s).total_seconds() // 60)
    return {"status": "ok", "time": _gio(_nay()), "last_measurement": None if s is None else _gio(s),
            "stale": tre is None or tre > SO_LIEU_CU_SAU_PHUT}


@api.get("/api/v1/plant")
def plant():
    return {"id": CH.MA, "name": CH.TEN, "latitude": CH.LAT, "longitude": CH.LON, "timezone": "Asia/Ho_Chi_Minh",
            "capacity_ac_mw": CH.CAP_AC, "capacity_dc_mwp": CH.CAP_DC,
            "location_confirmed": bool(CH.NM.get("toa_do_da_xac_nhan")),
            "capacity_confirmed": bool(CH.NM.get("cong_suat_da_xac_nhan"))}


@api.get("/api/v1/current")
def current():
    o = _bang_do()
    s = o["p_ac_mw"].last_valid_index()
    if s is None:
        raise Loi(503, "Chưa có số đo công suất nào.")
    hn = o.loc[o.index >= _nay().normalize(), "e_ac_mwh"].dropna()
    tre = int((_nay() - s).total_seconds() // 60)
    return {"time": _gio(s), "power_mw": _so(o.at[s, "p_ac_mw"]), "irradiance_wm2": _so(o.at[s, "ghi_wm2"], 1),
            "energy_today_mwh": _so(hn.sum()) if len(hn) else None,
            "energy_today_until": _gio(hn.index[-1] + pd.Timedelta(minutes=15)) if len(hn) else None,
            "age_minutes": tre, "stale": tre > SO_LIEU_CU_SAU_PHUT}


@api.get("/api/v1/actual")
def actual():
    tu, den = _khoang(1)
    try:
        buoc = int(request.args.get("step") or 15)
    except ValueError:
        buoc = 0
    if buoc not in (15, 30, 60):
        raise Loi(400, "'step' phải là 15, 30 hoặc 60.")
    o = _bang_do()
    d = o[(o.index >= tu) & (o.index < den + pd.Timedelta(days=1))]
    if buoc > 15 and len(d):
        # chi gop khoang co du moi moc 15 phut; thieu mot moc thi de trong, khong doan
        g, n = d.resample(f"{buoc}min"), buoc // 15
        d = pd.DataFrame({"p_ac_mw": g["p_ac_mw"].mean().where(g["p_ac_mw"].count() == n),
                          "e_ac_mwh": g["e_ac_mwh"].sum().where(g["e_ac_mwh"].count() == n),
                          "ghi_wm2": g["ghi_wm2"].mean().where(g["ghi_wm2"].count() == n)})
    return {"from": str(tu.date()), "to": str(den.date()), "step_minutes": buoc, "points": [
        {"time": _gio(t), "power_mw": _so(p), "energy_mwh": _so(e, 4), "irradiance_wm2": _so(g, 1)}
        for t, p, e, g in zip(d.index, d["p_ac_mw"], d["e_ac_mwh"], d["ghi_wm2"])]}


@api.get("/api/v1/forecast/latest")
def forecast_latest():
    f, cd = _chuc_nang(), _che_do()
    with KHO.mo() as k:
        r = k.execute(f"SELECT id FROM lan_du_bao l WHERE chuc_nang=?{cd} ORDER BY phat_hanh_utc DESC LIMIT 1",
                      (f,)).fetchone()
    if not r:
        raise Loi(404, f"Chưa có dự báo {f} nào của mô hình đã được phê duyệt." if cd else f"Chưa có dự báo {f} nào.")
    ct = _chi_tiet(r["id"])
    # moi moc deu da qua: chua co lan du bao nao moi hon (vi du vua doi mo hinh)
    cuoi = pd.Timestamp(ct["points"][-1]["time"]).tz_localize(None) + pd.Timedelta(minutes=ct["step_minutes"])
    return {**{k: v for k, v in ct.items() if k != "points"}, "expired": bool(cuoi <= _nay()), "points": ct["points"]}


@api.get("/api/v1/forecasts")
def forecasts():
    f, cd = _chuc_nang(), _che_do()
    tu, den = _khoang(30, 366)
    try:
        n = min(500, max(1, int(request.args.get("limit") or 50)))
    except ValueError:
        raise Loi(400, "'limit' phải là số nguyên.") from None
    dk, ts = KHO._loc(chuc_nang=f, tu=tu, den=den)
    with KHO.mo() as k:
        r = k.execute(f"""SELECT l.*, MIN(d.moc_utc) AS a, MAX(d.moc_utc) AS b, SUM(d.san_luong_mwh) AS e
                          FROM lan_du_bao l JOIN diem_du_bao d ON d.lan_id=l.id WHERE {dk}{cd}
                          GROUP BY l.id ORDER BY l.phat_hanh_utc DESC LIMIT ?""", (*ts, n)).fetchall()
    return {"from": str(tu.date()), "to": str(den.date()), "forecasts": [
        {**_lan(x), "first_time": _gio_utc(x["a"]), "last_time": _gio_utc(x["b"]), "energy_mwh": _so(x["e"])} for x in r]}


@api.get("/api/v1/forecasts/<lan_id>")
def forecast_one(lan_id):
    return _chi_tiet(lan_id)


def _moc(tu, den):
    return (tu - KHO.VN).strftime(KHO.DANG), (den + pd.Timedelta(days=1) - KHO.VN).strftime(KHO.DANG)


@api.get("/api/v1/comparison")
def comparison():
    f, cd = _chuc_nang(), _che_do()
    tu, den = _khoang(7)
    with KHO.mo() as k:
        # SQLite: khi dung MAX() thi cac cot con lai lay tu chinh dong co gia tri lon nhat
        r = k.execute(f"""SELECT d.moc_utc, d.cong_suat_mw, d.san_luong_mwh, d.thuc_te_mw, d.thuc_te_mwh, l.id,
                                 MAX(l.phat_hanh_utc) AS ph
                          FROM diem_du_bao d JOIN lan_du_bao l ON l.id=d.lan_id
                          WHERE l.chuc_nang=? AND d.moc_utc>=? AND d.moc_utc<? AND l.phat_hanh_utc<d.moc_utc{cd}
                          GROUP BY d.moc_utc ORDER BY d.moc_utc""", (f, *_moc(tu, den))).fetchall()
    return {"function": f, "from": str(tu.date()), "to": str(den.date()), "points": [
        {"time": _gio_utc(x["moc_utc"]), "forecast_power_mw": _so(x["cong_suat_mw"]),
         "actual_power_mw": _so(x["thuc_te_mw"]), "forecast_energy_mwh": _so(x["san_luong_mwh"], 4),
         "actual_energy_mwh": _so(x["thuc_te_mwh"], 4), "forecast_id": x["id"], "issued_at": _gio_utc(x["ph"])}
        for x in r]}


@api.get("/api/v1/accuracy")
def accuracy():
    cd = _che_do()
    tu, den = _khoang(30, 366)
    with KHO.mo() as k:
        c = pd.DataFrame([tuple(x) for x in k.execute(
            f"""SELECT l.chuc_nang, l.id, d.cong_suat_mw, d.thuc_te_mw FROM diem_du_bao d
                JOIN lan_du_bao l ON l.id=d.lan_id
                WHERE d.moc_utc>=? AND d.moc_utc<? AND {KHO.CHAM}{cd}""", _moc(tu, den))],
            columns=["fc", "id", "du_bao", "thuc_te"])
    ra = []
    for f, g in c[c["fc"].isin(FC)].groupby("fc"):
        s = H.tinh_chi_so(g["thuc_te"].values, g["du_bao"].values)
        ra.append({"function": f, "forecasts": int(g["id"].nunique()), "points": s["n"], "mae_mw": _so(s["MAE"]),
                   "rmse_mw": _so(s["RMSE"]), "nmae_percent": _so(s["NMAE_%"], 2), "bias_mw": _so(s["Bias"])})
    return {"from": str(tu.date()), "to": str(den.date()), "note": "Chỉ tính ban ngày và số đo đạt chất lượng.",
            "results": ra}


# ---------------------------------------------------------------- tai lieu
@api.get("/")
def tai_lieu():
    return render_template("api.html", ten=CH.TEN, goc=request.host_url.rstrip("/"), tl=TAI_LIEU, fc=FC,
                           gh=CAU_HINH["gioi_han_moi_phut"])


@api.get("/openapi.json")
def openapi():
    duong = {}
    for d, mo_ta, ts in TAI_LIEU:
        ds = [{"name": t, "in": "query", "required": False, "description": m, "schema": {"type": "string"}} for t, m in ts]
        if "{id}" in d:
            ds.append({"name": "id", "in": "path", "required": True, "schema": {"type": "string"}})
        duong[d] = {"get": {"summary": mo_ta, "parameters": ds, "responses": {
            "200": {"description": "Thành công"}, "401": {"description": "Thiếu hoặc sai khóa"}},
            **({"security": []} if d.endswith("/status") else {})}}
    return {"openapi": "3.0.3", "info": {"title": f"API {CH.TEN}", "version": "1.0"},
            "servers": [{"url": request.host_url.rstrip("/")}], "security": [{"khoa": []}],
            "components": {"securitySchemes": {"khoa": {"type": "apiKey", "in": "header", "name": "X-API-Key"}}},
            "paths": duong}


def bat_dau(log=print):
    """Mo cong API tren mot luong rieng. Loi mo cong thi bao, khong lam dung trang quan ly."""
    if not CAU_HINH["bat"]:
        return False
    from waitress import create_server
    cong = int(CAU_HINH["cong"])
    try:
        may = create_server(api, host="0.0.0.0", port=cong, threads=8, ident=None)
    except OSError as e:
        log(f"KHONG mo duoc cong API {cong}: {e}")
        return False
    threading.Thread(target=may.run, daemon=True, name="api").start()
    return cong
