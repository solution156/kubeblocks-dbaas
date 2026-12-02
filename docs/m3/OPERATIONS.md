# M3 Vận hành PostgreSQL

Pilot dùng physical full backup `pg-basebackup` của addon v1.0.2. BackupRepo dùng `pvc` với volume filesystem RWX riêng và reclaim `Retain`. Datasafed chạy với backend local trên volume mount. Restore giữ major PostgreSQL, component version, StorageClass và kích thước nguồn, tạo Cluster khác tên với PVC mới trong cùng DB namespace. Cần bảo đảm backup storage được mã hóa và có miền lỗi độc lập với nguồn trước khi đưa workload cần bảo toàn dữ liệu lên pilot. Phạm vi runbook là khôi phục từ full backup. PITR và restore khác cluster còn chờ use case và kiểm thử riêng. [Backup/restore addon v1.0.2](https://github.com/apecloud/kubeblocks-addons/tree/v1.0.2/examples/postgresql) · [StorageProvider PVC](https://github.com/apecloud/kubeblocks/blob/v1.0.2/deploy/helm/templates/storageprovider/pvc.yaml)

## Chuẩn bị

1. Bổ sung image DataProtection và Datasafed từ [BOM M3](../../artifacts/m3/ARTIFACT_BOM.csv) vào mirror, cùng stack M0. Đối chiếu digest/kiến trúc và CA. DataProtection pre-check RWX dùng tools, backup/restore dùng Spilo và Datasafed. Giữ cùng release operator/addon.
2. Khi được cấp quyền cập nhật lab, render Helm bằng values M0 và gắn `-f deploy/operations/kubeblocks.values.yaml`. Set cả `image.imagePullSecrets[0].name` và `dataProtection.image.imagePullSecrets[0].name` theo cùng Secret pull-only ở namespace operator và DB. Điền `dataProtection.encryptionKeySecretKeyRef.name` và `.key` từ Secret cấp riêng trong namespace operator, theo format release. Chạy Helm server-side dry run với ref thật trước upgrade. Chọn storage mã hóa, retention và quyền DBA. Không ghi Secret vào Git.
3. Chọn project lab riêng cùng context, định danh source, restore và run mới trong [mẫu drill](../../deploy/operations/postgresql/drill.example.json). Dùng StorageClass RWX riêng với dung lượng đã xác minh và quota đủ cho backup, nguồn và target. Dùng hai tên Cluster chưa được Argo quản lý. Scope bằng RBAC cho DBA được cấp tác vụ backup/restore và `pods/exec` trong namespace drill. Xác nhận CSI, retention, quyền truy cập storage và backup job được phép TCP/5432 tới nguồn theo label policy.

## Backup và restore tại lab

```bash
for stage in repo source; do
  python3 -m dbaas.postgresql_ops --environment "$env_file" --project "$project" \
    --settings "$drill_file" "$stage" > "$evidence_dir/$stage.json"
  kubectl --context "$context" create --dry-run=server -f "$evidence_dir/$stage.json"
  kubectl --context "$context" create -f "$evidence_dir/$stage.json"
done
deploy/operations/postgresql/restore-drill.sh "$context" "$env_file" "$project" "$drill_file"
```

Harness từ chối chạy nếu source thiếu annotation của drill hoặc Backup/target đã tồn tại. Bài thử tạo một marker, lấy full backup và chờ `Completed`, sau đó ghi marker thứ hai. Source phải đọc ra `1|1`. Harness yêu cầu Cluster restore có UID riêng, generation hiện tại, Restore CR `Completed` đúng backup và target đọc ra `1|0`. Kết quả chỉ được ghi khi thỏa tất cả kiểm tra. Đo RTO từ lúc gửi Cluster restore đến khi SQL xác nhận. RPO trên marker là chênh lệch thời điểm marker đã khôi phục và marker sau backup tại điểm cutover giả lập. Hai số này thuộc riêng lần drill.

Backup theo lịch dùng cùng method. Sau khi drill đạt, Platform đưa `spec.backup.enabled: true`, `method: pg-basebackup`, `repoName`, `cronExpression` UTC và `retentionPeriod` do DBA xác nhận vào Git desired của instance pilot qua change review. Đưa rule NetworkPolicy cho backup worker tới cổng SQL như source của drill. Đối chiếu controller sinh BackupSchedule đúng repo và một lần backup thực sự hoàn thành trước khi công bố lịch. [ClusterBackup v1.0.2](https://github.com/apecloud/kubeblocks/blob/v1.0.2/apis/apps/v1/cluster_types.go)

## Observability và audit

- Chọn Prometheus stack có PodMonitor/PrometheusRule và cấu hình scrape/alert theo labels trong [mẫu](../../deploy/operations/monitoring.example.json). Render với `python3 -m dbaas.postgresql_ops --environment "$env_file" --project "$project" --settings "$monitoring_file" monitoring`. Áp dụng sau khi Platform kiểm tra selector, ServiceAccount collector và alert route. PodMonitor dùng cổng `http-metrics` của addon. NetworkPolicy chỉ mở 9187 từ Pod collector đúng namespace và label. PromQL tách lỗi scrape và exporter không kết nối được database.
- Theo dõi Backup/Restore `status.phase`, `completionTimestamp` và lần backup hoàn thành gần nhất. So tuổi backup với mục tiêu đã duyệt. Đưa thông báo lỗi ảnh hưởng phục hồi tới DBA. Chạy `kubectl --context "$context" -n "$db_ns" get backups,restores,backupschedules` để đối chiếu. Dùng cảnh báo scrape hoặc drill thất bại để diễn tập tuyến xử lý đã duyệt trước khi pilot.
- [Audit policy](../../deploy/operations/audit-policy.yaml) là cấu hình mẫu để tích hợp vào chính sách API server hiện hữu. Giữ rule Metadata cho Secrets trước rule rộng hơn. Ghép metadata GitLab MR, Argo revision, UID Cluster, Backup và Restore. Bật tập trung log/retention theo policy, hạn chế đọc log và lọc URL/query metadata nhạy cảm trước khi chia sẻ. Portal log actor/project/instance/MR từ M2.

## Xử lý lỗi

- Pending backup hoặc repo chưa Ready. So StorageClass RWX, PVC Bound, quyền nhóm filesystem của pre-check, policy node và pull image nội bộ. Xem events theo namespace/UID trước khi retry.
- Backup thất bại. So BackupPolicy đúng method, repo và nhãn job. Kiểm tra TCP/5432, đủ dung lượng, primary và quyền replication. Tạo run mới sau khi giữ bằng chứng của run lỗi.
- Restore Failed hoặc SQL sai. Khoanh target, giữ PVC và artifacts. Kiểm tra thời điểm/UID backup, version, Restore CR, Job log đã lọc và marker query. Không cutover. Đánh dấu thất bại kể cả Cluster Running nếu marker thiếu hoặc thừa.
- Scrape down. Xác minh PodMonitor selector và port, ingress của collector, exporter container và đích alert. Không xem `up` là bằng chứng SQL thành công.

## Kết quả kiểm chứng

Bài thử PostgreSQL cục bộ đã chạy thật trên Spilo 17.5 theo digest M0 trong container `--network none`. `pg_basebackup` dạng tar được khôi phục vào data directory riêng. Kết quả source `1|1`, restore `1|0`. Bài thử này kiểm chứng SQL marker và khả năng phục hồi tar ở lớp PostgreSQL.

**M3 chưa nghiệm thu tại lab.** Chưa có Kubernetes CSI RWX, image mirror, BackupRepo, dataprotection job, Restore CR, RPO/RTO và diễn tập alert/audit từ môi trường được giao. Thu `result.txt`, `backup-evidence.txt`, trạng thái PVC/Job và bằng chứng audit/alert trong cửa sổ lab, sau đó lọc trước khi đính kèm.
