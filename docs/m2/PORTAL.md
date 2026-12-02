# M2 Portal self-service

## Quyết định framework

Repo chưa có portal, framework hay tích hợp IdP. Backstage có thể phù hợp khi đã có catalog và plugin ở môi trường. Pilot chọn WSGI với Python và Gunicorn pin, HTML render server và CSS nội bộ. Phần này gọi lại compiler M1, dùng GitLab MR làm hàng đợi duyệt và truy vấn Kubernetes/Argo để đọc trạng thái. Pilot chỉ cần một image, một wheel, hai cấu hình cục bộ và reverse proxy đã xác thực. Không cần metadata DB, frontend build hoặc CDN.

## Đường yêu cầu và quyền

- Người dùng qua reverse proxy IdP. Proxy xóa mọi header do client gửi mang tên `X-DBaaS-User`, `X-DBaaS-Groups`, `X-DBaaS-Proxy-Key` và chỉ đặt lại sau khi xác thực. Dùng khóa riêng ngẫu nhiên tối thiểu 256 bit, base64url và Secret được cấp quyền. Header group là danh sách phân cách dấu phẩy, giá trị phải khớp mapping project cục bộ. Restrict proxy namespace, Pod labels và đường truyền proxy → portal theo policy mạng. Kiểm tra spoof trực tiếp và spoof xuyên proxy trong lab.
- Portal chỉ đọc project thuộc group claim. POST yêu cầu đúng `Origin` HTTPS đã cấu hình. Mỗi bot GitLab chỉ có quyền trong repo của project và chỉ cần quyền tạo commit trên branch request và mở MR qua API. `main` tiếp tục được bảo vệ theo M1. Token bot và proxy key chỉ mount dưới dạng Secret. Danh tính người dùng được ghi trong mô tả MR và audit log của portal. [GitLab Commits API đúng tag](https://gitlab.com/gitlab-org/gitlab/-/blob/v18.11.0-ee/doc/api/commits.md) · [Merge Requests API](https://gitlab.com/gitlab-org/gitlab/-/blob/v18.11.0-ee/doc/api/merge_requests.md)
- Portal tạo cùng ba file canonical của M1, một branch theo định danh instance và MR vào `main`. Retry cùng nội dung tái sử dụng MR hoặc request đã merge. Đổi offering dưới cùng định danh trả conflict. Luồng vẫn cần phê duyệt GitLab và CI M1.
- Portal hiển thị Chờ duyệt, Đang cấp phát, Sẵn sàng hoặc Lỗi. GitOps Sync có revision riêng, tuổi reconcile quá 5 phút thì xem là Unknown. Ready dùng phase và observed generation. Portal chỉ hiển thị FQDN/cổng khi sẵn sàng và hướng dẫn lấy credential qua kênh của project. Service account chỉ được list Cluster trong DB namespaces và get Application đã chỉ định. Kết nối SQL kiểm chứng riêng.

## Build và chuẩn bị lab

Stage Gunicorn wheel theo [BOM](../../artifacts/m2/ARTIFACT_BOM.csv) vào `deploy/portal/wheelhouse/`. Dùng bản Python base từ mirror đã pin digest. Runner build chỉ cần tới mirror đã duyệt. Cài wheel diễn ra khi build với network tắt.

```bash
docker build --network=none --build-arg "PYTHON_IMAGE=$python_base_from_mirror" \
  --file deploy/portal/Dockerfile --tag "$portal_candidate" .
```

Đích push registry và quyền cần được giao riêng. Ghi commit/digest image đã build vào hồ sơ môi trường. Tạo hai file cục bộ từ [mẫu settings](../../deploy/portal/settings.example.json) và [mẫu workload](../../deploy/portal/workload.example.json).

- `settings` gồm HTTPS origins của portal/GitLab/Kube API, CA bundle path, đường SA token và proxy key, cùng mapping `projects.<id>.group` và `gitlabTokenFile`. Mount CA bundle như file riêng trong ConfigMap cấu hình, ví dụ ở `/config`, và dùng kube CA/token ở projected volume service account khi phù hợp. Container dùng `/credentials` cho các key riêng. Sau khi đổi GitLab token hoặc proxy key, restart portal trong cửa sổ được giao.
- `workload` gồm namespace portal riêng, image nội bộ dạng digest, tên ConfigMap, Secret credentials, imagePullSecret và namespace + Pod labels của proxy. ConfigMap có ít nhất `settings.json` và `environment.json` từ M1. Xác nhận namespace, egress tới DNS/GitLab/Kube API, CA on node và policy chặn truy cập trực tiếp trước khi đưa proxy lên.

```bash
python3 -m dbaas.portal_manifests --environment "$env_file" --workload "$workload_file" \
  > "$portal_objects"
kubectl --context "$context" apply --dry-run=server --validate=strict -f "$portal_objects"
kubectl --context "$context" apply -f "$portal_objects"
kubectl --context "$context" -n "$portal_ns" rollout status deployment/dbaas-portal
```

Sau khi được giao lab, đăng nhập hai group riêng. Gửi request, retry, đối chiếu đúng một MR, merge qua quy trình M1 rồi so revision, Ready và endpoint. Truy cập lại bằng group kia, thử thay project trong form và query. Dùng audit log, HTTP status và MR SHA đã lọc làm bằng chứng. Kiểm tra proxy loại bỏ header giả và bot bị từ chối direct push vào `main`.

Test fixture không cần hạ tầng chạy bằng `python3 -m unittest discover -s tests -v`. IdP, reverse proxy, GitLab, Argo, lab và bộ CA thật chưa xác minh. Kết quả tích hợp ở lab còn chờ.
