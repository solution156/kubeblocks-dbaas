# M4 Quyết định mở rộng

| Nhu cầu | Giao trong repo | Điều kiện thêm capability |
|---|---|---|
| Client tự động hóa | API HTTPS versioned trong portal Python hiện có. Submit và tra operation dùng cùng compiler, branch và MR. | Xác nhận IdP/proxy, máy gọi, tốc độ yêu cầu và quản lý danh tính trong pilot. |
| Operation, retry và audit | Khóa ổn định `project/instance`. GitLab MR và nhánh chính lưu các chuyển tiếp tới committed. Argo và KubeBlocks cung cấp trạng thái hiện tại sau merge. Log có actor/project/instance/MR. | Chỉ bổ sung worker, queue, API Go hoặc metadata DB nếu cần operation ngoài GitOps, replay, quota realtime hoặc audit bền vững mà GitLab và log hiện tại chưa đáp ứng. |
| Quota | `maxInstances` giới hạn số request đã merge theo project, dùng chung giữa các engine. So toàn bộ proposed Git tree. | Cần merge train hoặc quy trình merge tuần tự cập nhật base và pipeline trước từng merge. CPU, storage và runtime quota do Kubernetes `ResourceQuota` của môi trường quản lý. Định mức runtime và deprovision cần nhu cầu đã xác nhận. |
| Multi-cluster placement | Platform pin một đích Argo `clusterServer` cho pilot và namespace theo project. Request và API chỉ nhận offering và tên instance. | Cần cluster thứ hai đã xác minh với KubeBlocks/addon/CSI, datasource và quy định vị trí dữ liệu, architecture/digest mirror, network trust, quota còn lại và quyền Argo. Cần kiểm tra đích bị loại vì thiếu từng điều kiện, retry giữ đích đã commit và tránh hai controller cùng ghi. |
| Engine thứ hai | MySQL Community 8.4.7 qua addon v1.0.2. Opt-in từng project và đi qua cùng MR, status và quota. Cấu hình, smoke và full-backup/restore riêng. | Cần chạy các bước trong [hồ sơ MySQL](MYSQL.md) và duyệt bản patch, license, policy, dung lượng trước khi mở catalog pilot. |

## API và trạng thái operation

Thêm `automationTokenFile` vào mục project trong settings cục bộ M2. Cấp token riêng có ít nhất 256 bit, tách khỏi GitLab bot token và proxy key. Không lưu giá trị trong Git, audit log hoặc tham số dòng lệnh. Reverse proxy chuyển `Authorization` cho API HTTPS và tắt log header. Có thể giữ các project khác chỉ dùng UI bằng cách bỏ field. Trong GitOps environment, `projects.<id>.offerings` là tập catalog được duyệt. Mặc định chỉ có `postgres-dev@1`. `maxInstances` nếu được cấp là số nguyên không âm. Chỉ bật thêm offering sau khi runtime tương ứng đã được chuẩn bị.

`POST /api/v1/projects/{project}/requests` nhận JSON có `instance` và `offering`. Phản hồi `202` kèm `Location` khi chờ MR, hoặc `200` cho request đã commit. Gửi lại cùng project, instance và offering tái sử dụng cùng MR. Payload khác dưới cùng identity trả `409` khi offering hợp lệ. GitOps validator kiểm quota tại merge. API trả `202` cho việc nhận yêu cầu và có thể vẫn bị reviewer hoặc validator từ chối.

`GET /api/v1/projects/{project}/requests/{instance}` trả `pending_review`, `rejected`, `provisioning`, `ready` hoặc `error`. Nhánh sau merge có `revision`, `observedAt`, `sync` và `phase` khi truy cập upstream thành công. Retry trước khi MR được tạo xử lý theo branch đã ghi. Thất bại upstream trả `503`. Thời gian SQL và credential nằm ở luồng vận hành của từng engine.

Ví dụ nghiệm thu với file cấu hình curl chứa header Authorization do kênh đã cấp quyền tạo và quyền đọc hạn chế:

```bash
curl --fail-with-body --config "$curl_auth_file" --cacert "$portal_ca" \
  --header 'Content-Type: application/json' --data-binary "@$request_json" \
  "$portal_origin/api/v1/projects/$project/requests"
curl --fail-with-body --config "$curl_auth_file" --cacert "$portal_ca" \
  "$portal_origin/api/v1/projects/$project/requests/$instance"
```

Gửi lại POST và so một MR. Thử token project khác với cùng URL và xác nhận `403`. Mở hai MR vượt quota cộng dồn và xác nhận chỉ MR hợp lệ cuối cùng có thể merge với cơ chế cập nhật base. So revision/operation trước và sau merge. Các phép thử fixture nằm trong `tests/test_expansion.py` và `tests/test_gitops.py`. GitLab, proxy, Kubernetes, giới hạn quota và nhu cầu multi-cluster thực tế còn chờ xác minh.
