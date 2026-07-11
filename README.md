# CDN Scanner Panel

Panel web nhỏ gọn để quét một danh sách domain (file `.txt`) và nhận diện domain nào đang
sử dụng CDN nào, dựa trên **chuỗi CNAME** và **HTTP response headers**. Có menu chọn sẵn các
CDN phổ biến (Cloudflare, Akamai, Fastly, CloudFront, Google Cloud CDN, Azure CDN, Sucuri,
Imperva/Incapsula, StackPath, KeyCDN, CDN77, Edgio/Limelight, BunnyCDN, Netlify, Vercel, CacheFly).

> Dùng cho mục đích kiểm kê hạ tầng, audit hệ thống của chính bạn/khách hàng của bạn. Hãy
> chỉ quét các domain mà bạn có quyền kiểm tra.

## Cấu trúc thư mục

```
cdn-panel/
├── app.py                # Flask backend (API + job quét nền)
├── cdn_detector.py        # Logic nhận diện CDN (CNAME + headers)
├── templates/index.html   # Giao diện panel
├── static/style.css
├── static/script.js
├── domains/                # <-- đặt file .txt domain vào đây
├── results/                 # <-- kết quả JSON/CSV được lưu ở đây
├── install.sh                # Script cài đặt tự động cho Ubuntu
├── cdn-panel.service           # Template systemd service
└── requirements.txt
```

## Cài đặt trên Ubuntu

```bash
git clone https://github.com/caothemanh/cdn-panel cdn-panel
cd cdn-panel
sudo bash install.sh
```

Script `install.sh` sẽ:
1. Cài `python3`, `python3-venv`, `python3-pip`.
2. Tạo virtualenv `venv/` và cài các thư viện trong `requirements.txt`.
3. Tạo thư mục `domains/` và `results/` nếu chưa có.
4. Cài panel thành **systemd service** tên `cdn-panel`, tự khởi động cùng hệ thống.
5. In ra địa chỉ truy cập, mặc định `http://<ip-server>:8088`.

Đổi cổng mặc định (8088) bằng cách chạy:

```bash
sudo CDN_PANEL_PORT=9090 bash install.sh
```

## Cách dùng

1. Copy file `.txt` danh sách domain (mỗi dòng một domain) vào thư mục `domains/` trên
   server, ví dụ:

   ```
   /path/to/cdn-panel/domains/my_targets.txt
   ```

2. Mở panel trên trình duyệt (`http://<ip-server>:8088`).
3. Ở mục **01 Nguồn dữ liệu**, chọn tên file `.txt` vừa copy (bấm nút ↻ để làm mới danh sách
   nếu chưa thấy file).
4. Ở mục **02 Chọn CDN cần dò**, tick các CDN muốn kiểm tra, hoặc để trống để quét toàn bộ
   danh sách CDN hỗ trợ.
5. Bấm **Bắt đầu quét**. Thanh tiến trình sẽ cập nhật realtime.
6. Khi hoàn tất, bảng kết quả hiển thị domain / trạng thái resolve / CDN phát hiện / chuỗi
   CNAME. Có thể tải kết quả dạng **JSON** hoặc **CSV** ở góc bảng.

Mọi lần quét đều được lưu lại trong `results/` với tên dạng
`<ten_file_goc>_<yyyymmdd_hhmmss>.json/.csv` để đối chiếu lịch sử sau này.

**Tải lại trang không mất kết quả:** mỗi khi mở panel, giao diện tự động đọc file JSON của
lần quét gần nhất trong `results/` và hiển thị lại bảng — vì kết quả được lưu ở server, không
chỉ nằm trong bộ nhớ trình duyệt. Nếu muốn xem một lần quét cũ hơn, mở trực tiếp file JSON/CSV
tương ứng trong `results/`.

## Quản lý service

```bash
sudo systemctl status  cdn-panel
sudo systemctl restart cdn-panel
sudo systemctl stop    cdn-panel
journalctl -u cdn-panel -f      # xem log realtime
```

## Chạy thủ công (không dùng systemd)

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 app.py
```

## Cách nhận diện hoạt động

Với mỗi domain, panel sẽ:
1. Resolve DNS để xác nhận domain còn sống.
2. Lần theo chuỗi bản ghi **CNAME** (nếu có) — nhiều CDN gán domain khách hàng trỏ CNAME
   về một domain edge riêng (ví dụ `*.cloudfront.net`, `*.akamaiedge.net`, `*.fastly.net`...).
3. Gửi request HTTP(S) và kiểm tra các header đặc trưng (`Server`, `CF-RAY`, `X-Served-By`,
   `X-Amz-Cf-Id`, `Via`, ...).
4. Đối chiếu cả hai nguồn tín hiệu với danh sách chữ ký (signature) của từng CDN trong
   `cdn_detector.py`.

Muốn thêm CDN mới hoặc tinh chỉnh chữ ký nhận diện, chỉnh sửa dict `CDN_SIGNATURES` trong
`cdn_detector.py`.

## Giới hạn

- Đây là kỹ thuật nhận diện dựa trên dấu hiệu công khai (CNAME/headers), không phải lúc nào
  cũng chính xác 100% — một số hệ thống che giấu hoặc tùy biến header.
- Quét số lượng lớn domain cùng lúc có thể mất thời gian vì mỗi domain cần 1-2 lượt DNS +
  1 request HTTP. Có thể chỉnh `DEFAULT_TIMEOUT` trong `cdn_detector.py` nếu mạng chậm.
