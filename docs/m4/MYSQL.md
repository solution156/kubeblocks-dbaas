# MySQL Community pilot

Catalog `mysql-dev@1` là opt-in per project. Pin KubeBlocks Community `v1.0.2`, MySQL addon `1.0.2`, ComponentDefinition `mysql-8.4-1.0.2` và serviceVersion `8.4.7`. Chart `appVersion` mô tả mặc định của chart đa phiên bản. Artifact được pin theo release asset và ComponentVersion. OCI index của các image trong BOM có Linux amd64 và arm64. Kiểm tra license và patch theo policy trước khi mở pilot. [Chart nguồn](https://github.com/apecloud/kubeblocks-addons/tree/v1.0.2/addons/mysql) · [ComponentVersion](https://github.com/apecloud/kubeblocks-addons/blob/v1.0.2/addons/mysql/templates/cpmv.yaml) · [BOM](../../artifacts/m4/ARTIFACT_BOM.csv)

| Capability | Cấu hình pilot | Bằng chứng hoặc bước còn chờ |
|---|---|---|
| Provision và readiness | Một MySQL replica với PVC RWO, `DoNotTerminate`, Service primary ClusterIP trên 3306. | Schema và render được kiểm tra offline. Lab cần kiểm tra Cluster generation, PVC và endpoint. |
| Kết nối | Smoke Job ở client namespace, Secret scoped, image pin digest, TLS `REQUIRED` và kiểm version + `SELECT 1`. | Cần chạy Job và thử chặn client project khác khi chặn Internet. Nếu policy cần xác minh danh tính server, cấu hình CA và `VERIFY_IDENTITY` trước khi nghiệm thu theo policy đó. |
| Full backup/restore | `xtrabackup` action set của addon, image `apecloud/percona-xtrabackup:8.4` và DataProtection M3. Restore sang tên khác với PVC mới. | MySQL 8.4.7/XtraBackup 8.4.0-7 chạy cục bộ, source đọc `1|1`, restore đọc `1|0`. Lab còn cần Backup, Restore CR và audit. |
| HA, nâng cấp, incremental, snapshot và PITR | Chưa bật trong offering. Chart có định nghĩa cho các topology và version khác. | Cần nhu cầu, BOM bổ sung và bài kiểm chứng tương ứng trước khi bật. |

## Cài addon trong lab được giao

Stage chart đã kiểm checksum từ mirror. Giữ addon/operator cùng dòng đã pin, xác nhận CA máy chạy lẫn node và Secret pull trong các namespace. Dùng tag bất biến giữ OCI digest. Chart sinh definition cho các nhánh khác, chỉ cho phép ComponentVersion và thao tác đã đưa vào pilot. Rà image qua PodSpec, ComponentVersion, Ops và ActionSet. `image.registry` là host/project nội bộ, giữ repository path `apecloud/...`.

```bash
helm lint "$mysql_chart" -f deploy/engines/mysql/addon.values.yaml \
  --set-string "image.registry=$registry_prefix"
helm template kb-addon-mysql "$mysql_chart" -n "$operator_ns" \
  -f deploy/engines/mysql/addon.values.yaml --set-string "image.registry=$registry_prefix"
helm install kb-addon-mysql "$mysql_chart" --kube-context "$context" -n "$operator_ns" \
  -f deploy/engines/mysql/addon.values.yaml --set-string "image.registry=$registry_prefix" \
  --wait --timeout 5m
kubectl --context "$context" get componentdefinitions.apps.kubeblocks.io mysql-8.4-1.0.2
kubectl --context "$context" get componentversions.apps.kubeblocks.io mysql
```

Bật offering cho project thử nghiệm qua file cục bộ sau khi plugin và mirror sẵn sàng. Tạo request GitOps, kiểm thử review → Sync → Ready và quota chung với PostgreSQL. Dùng [mẫu drill MySQL](../../deploy/engines/mysql/drill.example.json) để render `probe-source` cho instance cần kiểm tra. Config tên source/restore/backup tách biệt. Chuẩn bị trước Secret chứa keys `username` và `password` trong client namespace, từ người quản lý credential đã cấp quyền. Kiểm `kubectl wait --for=condition=Complete` cho Job và log `1`. App dùng FQDN `<instance>-mysql.<db-namespace>.svc.<cluster-domain>`.

## Bài backup/restore trên lab

Dùng project lab riêng với hai tên mới ngoài Argo, CSI/RWX repo đã pre-check từ M3 và quyền DBA. KubeBlocks v1.0.2 đặt UID 0 cho container backup/restore. Kiểm tra admission và quyền mount theo policy của namespace drill. [Backup builder](https://github.com/apecloud/kubeblocks/blob/v1.0.2/pkg/dataprotection/backup/request.go) · [Restore builder](https://github.com/apecloud/kubeblocks/blob/v1.0.2/pkg/dataprotection/restore/builder.go)

```bash
render_mysql() {
  python3 -m dbaas.mysql_ops --environment "$env_file" --project "$project" \
    --settings "$drill_file" "$1" > "$evidence_dir/mysql-$1.json"
  kubectl --context "$context" create --dry-run=server -f "$evidence_dir/mysql-$1.json"
}
for stage in source backup restore probe-restore; do
  render_mysql "$stage"
done
kubectl --context "$context" create -f "$evidence_dir/mysql-source.json"
kubectl --context "$context" -n "$db_ns" wait --for=jsonpath='{.status.phase}'=Running \
  --timeout=10m "clusters.apps.kubeblocks.io/$source"
```

Từ kênh DBA, dùng MySQL client với file quyền đọc hạn chế chứa credentials và CA của lần thử. Tạo marker chỉ trên source drill đã duyệt:

```bash
mysql --defaults-extra-file="$source_client_cnf" <<'SQL'
CREATE DATABASE dbaas_restore_drill;
CREATE TABLE dbaas_restore_drill.markers (stage varchar(8) PRIMARY KEY);
INSERT INTO dbaas_restore_drill.markers VALUES ('before');
SQL
kubectl --context "$context" create -f "$evidence_dir/mysql-backup.json"
kubectl --context "$context" -n "$db_ns" wait --for=jsonpath='{.status.phase}'=Completed \
  --timeout=20m "backups.dataprotection.kubeblocks.io/$backup"
mysql --defaults-extra-file="$source_client_cnf" \
  -e "INSERT INTO dbaas_restore_drill.markers VALUES ('after')"
kubectl --context "$context" create -f "$evidence_dir/mysql-restore.json"
kubectl --context "$context" -n "$db_ns" wait --for=jsonpath='{.status.phase}'=Running \
  --timeout=20m "clusters.apps.kubeblocks.io/$target"
kubectl --context "$context" create -f "$evidence_dir/mysql-probe-restore.json"
kubectl --context "$context" -n "$client_ns" wait --for=condition=Complete \
  --timeout=150s "job/$target-sql-smoke"
mysql --defaults-extra-file="$restore_client_cnf" -BN \
  -e "SELECT CONCAT(SUM(stage='before'), '|', SUM(stage='after')) FROM dbaas_restore_drill.markers"
```

Đối chiếu `1|0`, Restore CR đúng Backup, target UID/PVC riêng, log Job `1`, thời gian và pull evidence từ mirror. Bài chạy cục bộ dùng network none, Unix socket và binary backup/prepare/copy-back từ image pin trong BOM. KubeBlocks, CSI, Datasafed, private CA, kết nối client và cách ly project còn cần xác minh ở lab.
