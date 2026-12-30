# Dự báo công suất điện mặt trời VSIP

Chương trình đọc số liệu từ máy chủ SQL Server của nhà máy (mỗi ngày một cơ sở dữ liệu
`ETArcYYYYMMDD`), tự học lại khi có ngày mới, và dự báo công suất qua trang web.

## Chạy: một lệnh duy nhất

Máy cần có **Python 3.10 trở lên**, vào được máy chủ dữ liệu và vào được internet.

```
python chay.py
```

Lần đầu chương trình tự cài thư viện (vài phút), hỏi mật khẩu máy chủ (khi gõ màn hình không hiện
chữ), rồi mở trang web tại **http://127.0.0.1:6002**. Nhấn Ctrl + C để dừng.

| Lệnh | Để làm gì |
|---|---|
| `python chay.py` | Chạy toàn bộ |
| `python chay.py --kiem-tra` | Chỉ thử kết nối máy chủ và đếm số ngày |
| `python chay.py --khong-may-chu` | Mở web với số liệu đã có, không đọc máy chủ |

Muốn chạy không cần người gõ mật khẩu thì đặt biến môi trường `VSIP_MAT_KHAU` trên máy đó.

## API cho các bên ngoài

API chỉ cho đọc, chạy ở cổng riêng **6003** cùng lúc với trang quản lý. Tài liệu để gửi cho các bên:
`http://<địa chỉ máy này>:6003`. Mỗi bên một khóa truy cập:

```
python chay.py --tao-khoa-api "Cong ty A"
python chay.py --xem-khoa-api
python chay.py --thu-hoi-khoa-api "Cong ty A"
```

**Chỉ mở cổng 6003 cho bên ngoài. Không bao giờ mở cổng 6002**: trang quản lý không có đăng nhập và
cho phép xóa, phê duyệt mô hình. API mặc định chỉ trả dự báo của mô hình đã được phê duyệt.

## Cấu hình: `cau_hinh.json`

- `vi_do`, `kinh_do`: tọa độ nhà máy. **Đang là số gần đúng.**
- `cong_suat_ac_mw`, `cong_suat_dc_mwp`: công suất lắp đặt. **Đang là số tạm.**
- `dia_chi`, `tai_khoan`: máy chủ dữ liệu. Nên dùng tài khoản chỉ có quyền đọc.

Sửa xong số nào thì đổi `toa_do_da_xac_nhan` hoặc `cong_suat_da_xac_nhan` thành `true` để tắt cảnh
báo trên web. Đổi tọa độ hoặc công suất rồi thì xóa thư mục `data/dataset`, chạy lại, rồi
học lại bằng lệnh `.venv\Scripts\python.exe tools\hoc_lai_dinh_ky.py --ep`.

Muốn cấu hình khác riêng cho một máy, tạo tệp `cau_hinh_rieng.json` chỉ gồm các mục cần đổi.
Không ghi mật khẩu vào hai tệp này.

## Chương trình tự làm gì

- Mỗi 30 phút: đọc phần số liệu mới. Ngày đã đọc xong thì không đọc lại.
- Có ngày mới: học lại trên toàn bộ số liệu. Dưới khoảng một tháng dùng công thức
  `công suất = hệ số × bức xạ`; đủ rồi tự chuyển sang học máy.
- Mỗi 3 giờ: lưu dự báo thời tiết của 7 nguồn.
- Tự dự báo theo lịch, không cần ai mở trang web: 4 giờ tới mỗi 30 phút; 1 và 2 ngày tới lúc 05:30
  và 17:00; 7 ngày tới lúc 05:30 thứ hai. Đổi giờ ở mục `lich_du_bao` trong `cau_hinh.json`.
- Mọi lần dự báo lưu vào `data/du_bao.sqlite3`, không bao giờ ghi đè. Có số đo thật thì tự ghép vào
  và tính sai số, xem ở mục "Lịch sử dự báo và sai số thật" trên web.
- Mô hình mới **không tự đưa vào vận hành**; người vận hành phê duyệt ở mục 6 trên web.

Thư mục `data/` (số liệu, mô hình, nhật ký) nằm riêng trên từng máy, không lên git.
Dự báo thời tiết lấy từ Open-Meteo; gói miễn phí chỉ dành cho mục đích phi thương mại.
