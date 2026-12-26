# vi-bigram-dict
Tự động tạo từ điển ghép từ tiếng Việt (học → hành, học → tập…) từ Wikipedia tiếng Việt.

## Cách chạy
1. Tạo repo GitHub mới, đẩy toàn bộ project lên nhánh mặc định:
   `git init -b main && git add . && git commit -m init && git remote add origin <URL> && git push -u origin main`
2. Settings → Actions → General → Workflow permissions → **Read and write**.
3. Tab Actions → Build dictionary → **Run workflow**. Sau đó tự chạy đến khi xong.

## Kết quả (tab Releases)
- `dictionary`: `dict_10000.json` … `dict_1000000.json` (chụp tại lúc đạt mốc), `final_*.json` (số đếm cuối, nên dùng bản này), `suggest.db` (SQLite cho Android).
- `checkpoint`: trạng thái để chạy tiếp. Xoá release này nếu muốn làm lại từ đầu.

Dừng khi đủ 1.000.000 cặp hoặc hết Wikipedia (khi đó có `final_all.json`).

## Định dạng JSON
`{"meta":{...},"words":{"học":[["sinh",120],["tập",95]]}}` (số chỉ minh hoạ)

## Dùng trên Android
Nên dùng `suggest.db`, không nạp cả JSON 1 triệu cặp vào RAM:
`SELECT next FROM bigram WHERE prev=? ORDER BY freq DESC LIMIT 3`
Chuyển từ người dùng gõ về chữ thường, Unicode NFC, kiểu dấu mới (hoà, không phải hòa).

## Chạy trên máy
`python build.py` (cần vài GB trống). Test: `python -m unittest discover -s tests`

## Giấy phép dữ liệu
Wikipedia: CC BY-SA 4.0, cần ghi nguồn khi phát hành từ điển.

## Xem log trực tiếp
Actions → lần chạy → job build → bước **Xử lý Wikipedia**. Mỗi 500 bài in tối đa 50 từ mới; đổi `--show 0` để in hết (log sẽ rất nặng).
