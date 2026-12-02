"""Internal WSGI portal, using the same GitOps compiler as M1."""
from datetime import datetime, timedelta, timezone
from functools import partial
from hmac import compare_digest
from html import escape
import json
import logging
import os
from pathlib import Path
import re
from urllib.parse import parse_qs, urlencode

from dbaas import gitops
from dbaas.portal_clients import Conflict, GitLab, HTTPS, Kubernetes, UpstreamError, optional

LOG = logging.getLogger("dbaas.portal")
USER = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.@-]{0,127}")
GROUP = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,127}")
STYLE = Path(__file__).with_name("portal.css")
STALE_AFTER = timedelta(minutes=5)
API_PATH = re.compile(r"/api/v1/projects/([a-z][a-z0-9-]{0,47})/requests(?:/([a-z][a-z0-9-]{0,31}))?")
STATE_LABELS = {"ready": "Sẵn sàng", "provisioning": "Đang cấp phát", "error": "Lỗi"}


def origin(value):
    parsed = gitops.https_url(value)
    if parsed.path or parsed.port == 0:
        raise gitops.Invalid("expected an HTTPS origin without a trailing slash")
    return f"{parsed.scheme}://{parsed.netloc}"


def read_token(path):
    value = Path(path).read_text().strip()
    if not re.fullmatch(r"[!-~]{16,1024}", value):
        raise gitops.Invalid("invalid token file")
    return value


def request_body(environ, content_type):
    if environ.get("CONTENT_TYPE", "").split(";")[0] != content_type:
        raise gitops.Invalid("invalid content type")
    size = int(environ.get("CONTENT_LENGTH") or 0)
    if not 0 < size <= 4096:
        raise gitops.Invalid("invalid body size")
    return environ["wsgi.input"].read(size).decode()


def form_values(environ, expected):
    form = parse_qs(request_body(environ, "application/x-www-form-urlencoded"), strict_parsing=True,
                    keep_blank_values=True, max_num_fields=len(expected))
    gitops.fields(form, expected)
    if any(len(values) != 1 for values in form.values()):
        raise gitops.Invalid("repeated form field")
    return {key: values[0] for key, values in form.items()}


def health(app, cluster, revision, now):
    app_status = (app or {}).get("status", {})
    sync = app_status.get("sync", {})
    fresh = False
    try:
        observed = datetime.fromisoformat(app_status["reconciledAt"])
        fresh = timedelta(0) <= now - observed <= STALE_AFTER
    except (KeyError, TypeError, ValueError):
        pass
    sync_label = sync.get("status", "Unknown") if fresh and sync.get("revision") == revision else "Unknown"
    state = (cluster or {}).get("status", {})
    generation = (cluster or {}).get("metadata", {}).get("generation")
    ready = generation is not None and state.get("observedGeneration") == generation
    operation = app_status.get("operationState", {})
    sync_failed = (fresh and operation.get("phase") in {"Failed", "Error"}
                   and operation.get("syncResult", {}).get("revision") == revision)
    failed = sync_failed or (ready and state.get("phase") in {"Failed", "Abnormal"})
    if failed:
        return "error", sync_label, state.get("phase", "Unknown")
    if sync_label == "Synced" and ready and state.get("phase") == "Running":
        return "ready", sync_label, "Running"
    return "provisioning", sync_label, state.get("phase", "Unknown") if ready else "Unknown"


def page(body):
    return ("""<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DBaaS</title><link rel="stylesheet" href="/portal.css"></head>
<body><header><a href="/">DBaaS</a></header><main>""" + body + "</main></body></html>")


def response(start, status, body, kind="text/html; charset=utf-8", extra=()):
    data = body.encode()
    start(status, [("Content-Type", kind), ("Content-Length", str(len(data))),
                   ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                   ("Referrer-Policy", "no-referrer"),
                   ("Content-Security-Policy", "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'"),
                   *extra])
    return [data]


class Portal:
    def __init__(self, config, catalog, settings, clients, kubernetes, proxy_key, automation=None):
        self.config = config
        self.catalog = catalog
        self.settings = settings
        self.clients = clients
        self.kubernetes = kubernetes
        self.proxy_key = proxy_key
        self.automation = automation or {}

    def identify(self, environ):
        key = environ.get("HTTP_X_DBAAS_PROXY_KEY", "")
        actor = environ.get("HTTP_X_DBAAS_USER", "")
        groups = environ.get("HTTP_X_DBAAS_GROUPS", "")
        if not key.isascii() or not compare_digest(key, self.proxy_key) or not USER.fullmatch(actor):
            return None, []
        group_set = {group.strip() for group in groups.split(",") if GROUP.fullmatch(group.strip())}
        return actor, sorted(project for project, settings in self.settings["projects"].items()
                             if settings["group"] in group_set)

    def visibility(self, project):
        return gitops.allowed_offerings(self.config, project, self.catalog)

    def submit(self, request, project, actor):
        generated = gitops.bundle(request, project, self.config, self.catalog)
        iid = self.clients[project].submit(request, generated, actor)
        LOG.info("%s", json.dumps({"event": "request", "actor": actor, "project": project,
                                   "instance": request["instance"], "mr": iid}))
        return iid

    def show(self, project, allowed, created):
        context = self.config["projects"][project]
        catalog = self.visibility(project)
        client = self.clients[project]
        links = "".join(f'<a href="/?{urlencode({"project": key})}">{escape(key)}</a>' for key in allowed)
        options = "".join(f'<option value="{escape(key)}">{escape(key)}</option>' for key in catalog)
        notice = '<p class="notice" role="status">Đã ghi nhận yêu cầu.</p>' if created else ""
        revision = client.branch_revision("main")
        app, clusters = self.kubernetes.state(context["databaseNamespace"], self.config["argoNamespace"], project)
        records = {row["instance"]: row for row in client.instances(project, self.catalog, revision)}
        now = datetime.now(timezone.utc)

        rows = []
        for name, request in sorted(records.items()):
            state, sync, phase = health(app, clusters.get(name), revision, now)
            engine = gitops.ENGINES[self.catalog[request["offering"]]["engine"]]
            host = engine.endpoint(name, context["databaseNamespace"], self.config["clusterDomain"])
            target = f"<code>{escape(host)}:{engine.PORT}</code>" if state == "ready" else "—"
            rows.append((name, request["offering"], STATE_LABELS[state], sync, phase, target))
        for mr in client.pages("/merge_requests", state="opened", target_branch="main"):
            branch = mr["source_branch"]
            if not branch.startswith("dbaas-") or mr.get("source_project_id") != context["gitlabID"]:
                continue
            name = gitops.slug(branch.removeprefix("dbaas-"), 32)
            if name in records or type(mr["iid"]) is not int or mr["iid"] <= 0:
                continue
            url = context["repoURL"].removesuffix(".git").rstrip("/") + f'/-/merge_requests/{mr["iid"]}'
            rows.append((name, "—", "Chờ duyệt", "—", "—", f'<a href="{escape(url)}">MR !{mr["iid"]}</a>'))
        table = "".join("<tr>" + "".join(f"<td>{escape(value)}</td>" for value in row[:5])
                        + f"<td>{row[5]}</td></tr>" for row in sorted(rows))
        if not table:
            table = '<tr><td colspan="6" class="muted">Project chưa có yêu cầu.</td></tr>'
        return page(f"""<nav aria-label="Projects">{links}</nav>
<section class="heading"><div><p class="eyebrow">Project</p><h1>{escape(project)}</h1></div>
<time datetime="{now.isoformat()}">Quan sát lúc {now:%H:%M:%S} UTC</time></section>
{notice}
<section class="panel"><h2>Yêu cầu database</h2>
<form method="post" action="/request"><input type="hidden" name="project" value="{escape(project)}">
<label>Tên instance<input name="instance" placeholder="Tên DNS, tối đa 32 ký tự"
 maxlength="32" pattern="[a-z][a-z0-9&#92;-]*" required></label>
<label>Offering<select name="offering" required>{options}</select></label>
<button type="submit">Gửi yêu cầu</button></form></section>
<section class="panel"><h2>Instances</h2><div class="table"><table>
<thead><tr><th>Instance</th><th>Offering</th><th>Trạng thái</th><th>GitOps Sync</th>
<th>KubeBlocks</th><th>Kết nối / MR</th></tr></thead><tbody>{table}</tbody></table></div>
<p class="muted">Lấy credential qua kênh đã cấp quyền của project.
Kết quả kiểm tra SQL được thu riêng trong lab.</p></section>""")

    def api(self, environ, send, project, instance):
        def reply(status, data, extra=()):
            return send(status, gitops.encode(data), "application/json; charset=utf-8", extra)

        token = self.automation.get(project)
        header = environ.get("HTTP_AUTHORIZATION", "")
        if token is None or not header.isascii() or not compare_digest(header, f"Bearer {token}"):
            return reply("403 Forbidden", {"error": "forbidden"})
        method = environ.get("REQUEST_METHOD")
        try:
            if method == "POST" and instance is None:
                payload = gitops.decode(request_body(environ, "application/json"))
                gitops.fields(payload, ("instance", "offering"))
                request = {"project": project, **payload}
                iid = self.submit(request, project, f"automation:{project}")
                name = request["instance"]
                location = f"/api/v1/projects/{project}/requests/{name}"
                result = {"instance": name, "project": project, "mergeRequest": iid,
                          "state": "pending_review" if iid is not None else "committed"}
                return reply("202 Accepted" if iid is not None else "200 OK", result, (("Location", location),))
            if method == "GET" and instance is not None:
                return self.operation(project, gitops.slug(instance, 32), reply)
            return reply("405 Method Not Allowed", {"error": "method_not_allowed"},
                         (("Allow", "POST" if instance is None else "GET"),))
        except Conflict:
            return reply("409 Conflict", {"error": "instance_conflict"})
        except (gitops.Invalid, ValueError):
            return reply("400 Bad Request", {"error": "invalid_request"})
        except (UpstreamError, KeyError, TypeError, OSError):
            return reply("503 Service Unavailable", {"error": "upstream_unavailable"})

    def operation(self, project, instance, reply):
        client = self.clients[project]
        location = self.config["projects"][project]
        revision = client.branch_revision("main")
        result = {"project": project, "instance": instance}
        saved = optional(client.file, f"requests/{instance}.json", revision)
        if saved is None:
            branch = f"dbaas-{instance}"
            iid = client.matching_mr(branch)
            state = "pending_review"
            if iid is None:
                iid = client.matching_mr(branch, "closed")
                state = "rejected"
            if iid is None:
                return reply("404 Not Found", {"error": "unknown_instance"})
            return reply("200 OK", {**result, "mergeRequest": iid, "state": state})
        request = gitops.decode(saved)
        gitops.validate_request(request, project, self.catalog)
        if request["instance"] != instance:
            raise UpstreamError()
        app, clusters = self.kubernetes.state(location["databaseNamespace"], self.config["argoNamespace"], project)
        now = datetime.now(timezone.utc)
        state, sync, phase = health(app, clusters.get(instance), revision, now)
        return reply("200 OK", {**result, "state": state, "sync": sync, "phase": phase,
                                "revision": revision, "observedAt": now.isoformat()})

    def __call__(self, environ, start):
        send = partial(response, start)
        path = environ.get("PATH_INFO", "")
        method = environ.get("REQUEST_METHOD")
        if method == "GET" and path == "/healthz":
            return send("200 OK", "ok\n", "text/plain; charset=utf-8")
        if method == "GET" and path == "/portal.css":
            return send("200 OK", STYLE.read_text(), "text/css; charset=utf-8")
        match = API_PATH.fullmatch(path)
        if match:
            return self.api(environ, send, *match.groups())
        actor, allowed = self.identify(environ)
        if not allowed:
            return send("403 Forbidden", page("<h1>Không có quyền truy cập</h1>"))
        try:
            if method == "GET" and path == "/":
                query = parse_qs(environ.get("QUERY_STRING", ""), max_num_fields=4)
                selected = query.get("project", allowed[:1])
                if len(selected) != 1 or selected[0] not in allowed:
                    return send("403 Forbidden", page("<h1>Không có quyền truy cập project</h1>"))
                return send("200 OK", self.show(selected[0], allowed, query.get("created") == ["1"]))
            if method == "POST" and path == "/request":
                if environ.get("HTTP_ORIGIN") != self.settings["publicOrigin"]:
                    return send("403 Forbidden", page("<h1>Origin chưa được cấp quyền</h1>"))
                request = form_values(environ, ("project", "instance", "offering"))
                project = request["project"]
                if project not in allowed:
                    return send("403 Forbidden", page("<h1>Không có quyền truy cập project</h1>"))
                self.submit(request, project, actor)
                location = "/?" + urlencode({"project": project, "created": 1})
                return send("303 See Other", "", extra=(("Location", location),))
            return send("404 Not Found", page("<h1>Không tìm thấy trang</h1>"))
        except Conflict:
            return send("409 Conflict", page("<h1>Tên instance đã được yêu cầu với cấu hình khác</h1>"))
        except (gitops.Invalid, ValueError):
            return send("400 Bad Request", page("<h1>Dữ liệu yêu cầu không hợp lệ</h1>"))
        except (UpstreamError, KeyError, TypeError, OSError):
            return send("503 Service Unavailable", page("<h1>Chưa đọc được trạng thái</h1><p>Hãy thử lại.</p>"))


def create_application():
    settings = gitops.load(os.environ["DBAAS_PORTAL_CONFIG"])
    gitops.fields(settings, ("publicOrigin", "gitlabOrigin", "gitlabCA", "kubernetesOrigin",
                             "kubernetesCA", "kubernetesTokenFile", "proxyKeyFile", "projects"))
    config = gitops.environment(gitops.load(os.environ["DBAAS_ENVIRONMENT"]))
    public = origin(settings["publicOrigin"])
    gitlab_origin = origin(settings["gitlabOrigin"])
    gitops.fields(settings["projects"], config["projects"])
    gitlab = HTTPS(gitlab_origin, settings["gitlabCA"])
    clients = {}
    gitlab_tokens = set()
    automation = {}
    for project, entry in settings["projects"].items():
        required = {"group", "gitlabTokenFile"}
        if not isinstance(entry, dict) or not required <= entry.keys() <= required | {"automationTokenFile"}:
            raise gitops.Invalid("unexpected or missing portal project fields")
        if not isinstance(entry["group"], str) or not GROUP.fullmatch(entry["group"]):
            raise gitops.Invalid("invalid group mapping")
        location = config["projects"][project]
        repo = gitops.https_url(location["repoURL"])
        if f"{repo.scheme}://{repo.netloc}" != gitlab_origin:
            raise gitops.Invalid("repository is outside the configured GitLab origin")
        gitlab_token = read_token(entry["gitlabTokenFile"])
        if gitlab_token in gitlab_tokens:
            raise gitops.Invalid("GitLab tokens must be distinct per project")
        gitlab_tokens.add(gitlab_token)
        clients[project] = GitLab(gitlab, location["gitlabID"], gitlab_token)
        if "automationTokenFile" in entry:
            token = read_token(entry["automationTokenFile"])
            if len(token) < 43 or token in automation.values():
                raise gitops.Invalid("automation tokens must be strong and unique per project")
            automation[project] = token
    if gitlab_tokens.intersection(automation.values()):
        raise gitops.Invalid("automation tokens must differ from GitLab tokens")
    kube = Kubernetes(HTTPS(origin(settings["kubernetesOrigin"]), settings["kubernetesCA"]),
                      Path(settings["kubernetesTokenFile"]))
    key = read_token(settings["proxyKeyFile"])
    if len(key) < 43 or key in automation.values() or key in gitlab_tokens:
        raise gitops.Invalid("proxy key needs 256 bits of entropy")
    settings["publicOrigin"] = public
    logging.basicConfig(level=logging.INFO)
    return Portal(config, gitops.load(gitops.CATALOG), settings, clients, kube, key, automation)
