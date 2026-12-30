"""Exercise the candidate JAR in a disposable prod-profile stack. No provider or project .env is used."""
import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from e2e import Client
from release.project_version import candidate_jar
from verify_postgres import POSTGRES_IMAGE
from verify_teams import exercise as exercise_teams


ROOT = Path(__file__).resolve().parents[1]
OBS = ROOT / "deploy/observability"
AM = "prom/alertmanager@sha256:4e3d029e69c7f61dd53a2b31a3dc427a2b81736cffca185c0854075e07969e36"
MAIL = "axllent/mailpit@sha256:1f1a10999bb1ff72519f4d2693b1e08d878dd90f3beeb6abb5ecf1889f960721"
RUNTIME = "eclipse-temurin:21-jre-alpine-3.24@sha256:5d7689f47d670aca766b9503a70bccc2d73b4eb9221ae8f714ae958313c4ce70"
CADDY = "caddy:2.11.9-alpine@sha256:71d41fe4b1ae92a058abc87afe614178b996d8a6b96d0f4c71ae30606e5927e3"
V9_APP = "ghcr.io/wangjinyangx/causelume-app@sha256:208e871f0fd10ebdbd903bc244c9196271d74b11da45a12db21c891a5036ef17"
V9_AGENT = "ghcr.io/wangjinyangx/causelume-agent@sha256:39c3115ed9c29035261888ed4e8fdc1966adcda68576568b07f99a792d710af7"


def wait_for(label, read, matches=bool, timeout=90):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = read()
        if matches(value):
            return value
        time.sleep(1)
    raise TimeoutError(label)


def ready(url):
    try:
        with urlopen(url, timeout=3) as response:
            return response.status == 200
    except (URLError, ConnectionError, TimeoutError):
        return False


def enrolled(app, name, password):
    client = Client(app)
    actor = client.call("/api/login", {"username": name, "password": password})
    assert actor["enrollmentRequired"]
    seed = client.call("/api/account/mfa/enroll", {"password": password})["secret"]
    digest = hmac.digest(base64.b32decode(seed), (int(time.time()) // 30).to_bytes(8, "big"), "sha1")
    offset = digest[-1] & 15
    code = (int.from_bytes(digest[offset:offset+4], "big") & 0x7fffffff) % 1000000
    client.recovery_code = client.call("/api/account/mfa/confirm", {"code": f"{code:06d}"})["recoveryCodes"][0]
    assert client.call("/api/me")["mfaEnabled"]
    return client


def exercise(origin, keys, management_token, *, v9):
    app = origin("app", 8080)
    example = origin("example-service", 8085)
    mail = Client(origin("mail", 8025))
    manager = Client(origin("alertmanager", 9093))
    for url in (app + "/api/health", example + "/actuator/health", manager.base + "/-/ready",
                origin("loki", 3100) + "/ready", origin("prometheus", 9090) + "/-/ready"):
        wait_for(url, lambda: ready(url))
    metrics = origin("app", 9091) + "/actuator/prometheus"
    assert_http_status(Request(metrics), 401)
    with urlopen(Request(metrics, headers={"Authorization": "Bearer " + management_token}), timeout=5) as response:
        assert b"jvm_" in response.read()
    gateway = origin("query-gateway", 9090)
    assert ready(gateway + "/-/ready")
    assert_http_status(Request(gateway + "/api/v1/query", data=b"query=up"), 403)
    print("PASS protected management metrics and read-only observation gateway", flush=True)
    admin = enrolled(app, "admin", keys["APP_ADMIN_PASSWORD"])
    owner = enrolled(app, "operator", keys["APP_OPERATOR_PASSWORD"])
    owner_id = owner.call("/api/me")["id"]
    recipient = "candidate-owner@example.invalid"
    owner.call("/api/account/profile", {"email": recipient})
    service = {"name": "example-service", "description": "Candidate only", "resource": "local"}
    sid = admin.call("/api/services", service)["id"]
    admin.call(f"/api/services/{sid}", {**service, "ownerId": owner_id, "environment": "local",
               "active": True, "sourceId": "prom-loki", "serviceLabel": "example-service", "version": 0})
    assert admin.call(f"/api/services/{sid}/source-check")["available"]
    print("PASS production MFA enrollment, least-privilege runtime and approved source", flush=True)

    def now():
        return datetime.now(timezone.utc)

    labels = 'service="example-service",environment="local"' + ('' if v9 else ',team="default"')

    def observed_events(left, right):
        # The file also contains plain Spring startup logs. Select only the two demo events.
        query = '{' + labels + '} | json | __error__="" | event=~"request_failed|health_ok"'
        logs = Client(origin("loki", 3100)).call("/loki/api/v1/query_range?" + urlencode({
            "query": query, "start": int(left.timestamp()) * 10**9 + 1, "end": int(right.timestamp()) * 10**9 + 1}))
        return [stream["stream"]["event"] for stream in logs["data"]["result"] for _ in stream["values"]]

    def samples(left, right, action):
        events = observed_events(left, right)
        if events.count("request_failed" if action == "error" else "health_ok") < 2:
            return False
        status = 503 if action == "error" else 200
        counter = 'http_server_requests_seconds_count{' + labels + f',status="{status}"' + '}'
        metrics = Client(origin("prometheus", 9090)).call("/api/v1/query?" + urlencode({
            "query": f"sum(increase({counter}[8s]))", "time": right.isoformat()}))
        return any(float(row["value"][1]) > 0 for row in metrics["data"]["result"])

    def traffic(action, status):
        start = now().replace(microsecond=0) + timedelta(seconds=1)
        # Leave a scrape on either side of the requests, with two equally long windows.
        time.sleep(max(0, (start + timedelta(seconds=2) - now()).total_seconds()))
        for _ in range(2):
            assert_http_status(Request(example + "/example/" + action, data=b""), status)
        end = start + timedelta(seconds=8)
        time.sleep(max(0, (end - now()).total_seconds()))
        wait_for("fixed window log and counter " + action, lambda: samples(start, end, action), timeout=20)
        return start, end

    warmup = now() - timedelta(seconds=1)
    assert_http_status(Request(example + "/example/error", data=b""), 503)
    assert_http_status(Request(example + "/example/healthy", data=b""), 200)
    wait_for("warm-up observations", lambda: admin.call(f"/api/services/{sid}/source-check"),
             lambda result: all(check["sampleStatus"] == "present" for check in result["checks"]))
    wait_for("warm-up events", lambda: observed_events(warmup, now()),
             lambda events: {"request_failed", "health_ok"} <= set(events))
    start, end = traffic("error", 503)
    event = {"labels": {"service": "example-service", "severity": "critical", "alertname": "CandidateFailure"},
             "annotations": {"summary": "Candidate example failure"}, "startsAt": start.isoformat()}
    manager.call("/api/v2/alerts", [{**event, "endsAt": (now() + timedelta(minutes=10)).isoformat()}])
    tickets = wait_for("Alertmanager webhook -> ticket", lambda: owner.call(f"/api/tickets/page?serviceId={sid}"),
                       lambda page: page["total"] == 1)
    ticket = tickets["items"][0]
    assert ticket["status"] == "ASSIGNED" and ticket["assigneeId"] == owner_id
    route = f"/api/tickets/{ticket['id']}"
    wait_for("owner notification and SMTP acknowledgement", lambda: owner.call("/api/notifications")["items"],
             lambda rows: any(r["ticketId"] == ticket["id"] and r["mailStatus"] == "SENT" for r in rows))
    assert any(to["Address"] == recipient for message in mail.call("/api/v1/messages")["messages"] for to in message["To"])
    owner.call(route + "/actions", {"action": "START", "version": ticket["version"], "note": "Inspect example errors"})
    print("PASS real Alertmanager webhook, automatic assignment, inbox and SMTP delivery", flush=True)

    def freeze(left, right, event_name):
        task = owner.call("/api/tasks", {"ticketId": ticket["id"], "requestId": str(uuid4()),
                          "windowStart": left.isoformat(), "windowEnd": right.isoformat()})
        task = wait_for("offline investigation", lambda: owner.call(f"/api/tasks/{task['id']}"),
                        lambda item: item["status"] in ("SUCCEEDED", "FAILED"))
        assert task["status"] == "SUCCEEDED", task["error"]
        result = task["result"]
        assert result["mode"] == "offline" and result["sourceId"] == "prom-loki" and result["snapshotId"]
        views = result["observations"]
        assert any(s["event"] == event_name for s in views["logs"]["samples"]), views
        return task, {s["signal"]: s["value"] for s in views["metrics"]["samples"]}

    task, before = freeze(start, end, "request_failed")
    assert before["errors"] > 0
    ids = [task["id"]]
    note = "Checked recovery and service health"
    if not v9:
        second, after = freeze(*traffic("healthy", 200), "health_ok")
        assert after["requests"] > 0 and after["errors"] == 0 and after["min_up"] == 1, after
        ids.append(second["id"])
        pair = owner.call(f"/api/tasks/compare?before={ids[0]}&after={ids[1]}")
        assert pair["comparable"] and not pair["reasons"], pair["reasons"]
        assert [pair[key]["id"] for key in ("before", "after")] == ids
        assert pair["deltas"]["errors"] == -before["errors"]
        assert "重新采样" in task["result"]["recommendation"]
        note = f"Investigations #{ids[0]} and #{ids[1]}: resampled after HTTP 503, verified HTTP 200"
        print("PASS frozen Prometheus and Loki comparison, 503 to 200", flush=True)

    manager.call("/api/v2/alerts", [{**event, "endsAt": now().isoformat()}])
    ticket = wait_for("Alertmanager resolved delivery", lambda: owner.call(route),
                      lambda item: any(e["action"] == "ALERT_RESOLVED" for e in item["timeline"]))
    assert ticket["status"] == "PROCESSING"
    ticket = owner.call(route + "/actions", {"action": "VERIFY", "version": ticket["version"],
                        "verification": "PASSED", "note": note})
    review = {"impact": "Synthetic test requests", "startedAt": start.isoformat(), "endedAt": now().isoformat(),
              "cause": "Explicitly injected example fault", "uncertainty": "Candidate traffic only"}
    owner.call(route + "/actions", {"action": "CLOSE", "version": ticket["version"], "note": "Candidate review",
                                    "postmortem": review})
    report = owner.call(route + "/export?format=json", {})
    assert report["ticket"]["status"] == "CLOSED" and report["ticket"]["cause"] == review["cause"]
    assert [item["id"] for item in report["investigations"]] == ids
    assert any(row["action"] == "VERIFY" and row["note"] == note for row in report["timeline"])
    print("PASS recovery signal, human verification, structured review, closure and authorized export", flush=True)
    return admin


def assert_http_status(req, status):
    try:
        with urlopen(req, timeout=5) as response:
            actual = response.status
    except HTTPError as error:
        actual = error.code
    assert actual == status, (req.full_url, status, actual)


def manifest(root, jar, runtime, agent_runtime, backup_image, keys, app_image=None, agent_image=None, pre_upgrade=False):
    def bind(path, target):
        return {"type": "bind", "source": str(path.resolve()), "target": target, "read_only": True}

    def node(**config):
        return {"networks": ["contract"], **config}

    files = {}
    for name, value in keys.items():
        path = root / name
        path.write_text(value, encoding="ascii")
        files[name] = {"file": str(path)}
    source = root / "sources.json"
    source.write_text(json.dumps([{"id": "prom-loki", "name": "Candidate", **({} if pre_upgrade else {"teamScoped": True}),
        "prometheus": {"url": "http://query-gateway:9090"}, "loki": {"url": "http://query-gateway:3100"}}]))
    alloy = root / "alloy-teams.conf"
    alloy.write_text((OBS / "config.alloy").read_text().replace(
        '"service" = "example-service", "environment" = "local"',
        '"service" = "example-service", "environment" = "local", "team" = "default"'))
    registry = root / "alertmanager-teams.json"
    registry.write_text(json.dumps([{"id": team, "team": team, "token": keys["ALERTMANAGER_" + team.upper() + "_TOKEN"]}
                                    for team in ("alpha", "beta")]))
    alert = root / "alertmanager.yml"
    alert.write_text("""route:
  receiver: unused
  group_by: [alertname, team]
  routes:
    - receiver: candidate
      matchers: ['alertname="CandidateFailure"']
      group_wait: 0s
      group_interval: 1s
""" + "".join(f"""    - receiver: {team}
      matchers: ['alertname="TeamContract"', 'team="{team}"']
      group_wait: 0s
      group_interval: 1s
""" for team in ("alpha", "beta")) + """receivers:
  - name: unused
  - name: candidate
    webhook_configs:
      - url: http://app:8080/api/integrations/alertmanager/primary
        send_resolved: true
        http_config:
          authorization:
            credentials_file: /run/secrets/ALERTMANAGER_TOKEN
""" + "".join(f"""  - name: {team}
    webhook_configs:
      - url: http://app:8080/api/integrations/alertmanager/{team}
        send_resolved: true
        http_config:
          authorization:
            credentials_file: /run/secrets/ALERTMANAGER_{team.upper()}_TOKEN
""" for team in ("alpha", "beta")))
    agent = node(environment={"AGENT_MODE": "offline", "BIND_HOST": "0.0.0.0", "SOURCE_REGISTRY_FILE": "/sources.json",
                              "AGENT_TOKEN_FILE": "/run/secrets/AGENT_TOKEN"}, secrets=["AGENT_TOKEN"],
                 volumes=[bind(source, "/sources.json")], ports=["127.0.0.1::8091"])
    if agent_image:
        agent.update(image=agent_image)
    elif agent_runtime:
        agent.update(image=agent_runtime, entrypoint=["python", "/candidate/investigator.py"])
        agent["volumes"].append(bind(ROOT / "agent", "/candidate"))
    else:
        agent["build"] = {"context": str(ROOT), "dockerfile": "agent/Dockerfile"}
    dbkeys = ["POSTGRES_PASSWORD", "APP_DB_PASSWORD", "APP_MIGRATOR_PASSWORD"]
    db_environment = {"POSTGRES_DB": "causelume", "POSTGRES_USER": "causelume_owner",
                      "POSTGRES_PASSWORD_FILE": "/run/secrets/POSTGRES_PASSWORD"}
    db_health = {"test": ["CMD", "pg_isready", "-h", "127.0.0.1", "-U", "causelume_owner", "-d", "causelume"],
                 "interval":"2s", "timeout":"3s", "retries":30}
    roles = bind(ROOT / "deploy/postgres/10-roles.sh", "/docker-entrypoint-initdb.d/10-roles.sh")
    backup = node(profiles=["recovery"], secrets=["APP_DB_PASSWORD", "APP_MIGRATOR_PASSWORD", "RESTIC_PASSWORD"],
                  environment={"RESTIC_REPOSITORY": "/repository", "APP_RELEASE": "candidate"},
                  volumes=["repository:/repository", "backup-work:/work", "restored:/restore",
                           bind(ROOT / "agent/holmes-observations.yaml", "/config/agent/holmes-observations.yaml"),
                           bind(ROOT / "agent/holmes-models.yaml", "/config/agent/holmes-models.yaml"),
                           bind(source, "/config/sources.json"), bind(root / "APP_MFA_KEY", "/config/secrets/APP_MFA_KEY")])
    if backup_image:
        backup["image"] = backup_image
    else:
        backup["build"] = {"context": str(ROOT / "deploy/backup")}
    app_runtime = app_image or runtime
    app_jar = "/app/server.jar" if app_image else "/candidate.jar"
    app_mount = [] if app_image else [bind(jar, app_jar)]
    return {"secrets": files, "volumes": {v: {} for v in ("repository", "backup-work", "restored")}, "services": {
        "backup": backup,
        "restore-postgres": node(image=POSTGRES_IMAGE, tmpfs=["/var/lib/postgresql"], profiles=["recovery"],
                                 secrets=dbkeys, volumes=[roles], environment=db_environment, healthcheck=db_health),
        "query-gateway": node(image=CADDY, ports=["127.0.0.1::9090"],
                              volumes=[bind(ROOT / "deploy/caddy/query.Caddyfile", "/etc/caddy/Caddyfile")]),
        "alloy": {"volumes": [bind(alloy, "/etc/alloy/config.alloy")]},
        "postgres": node(image=POSTGRES_IMAGE, tmpfs=["/var/lib/postgresql"], secrets=dbkeys,
                         environment=db_environment,
                         volumes=[roles],
                         healthcheck=db_health),
        "agent": agent,
        "migrate": node(image=app_runtime, entrypoint=["java", "-jar", app_jar, "storage", "migrate-pg"],
                        volumes=app_mount, secrets=["APP_MIGRATOR_PASSWORD"],
                        environment={"APP_DB_URL":"jdbc:postgresql://postgres:5432/causelume"},
                        depends_on={"postgres":{"condition":"service_healthy"}}),
        "app": node(image=app_runtime, entrypoint=["java", "-jar", app_jar],
                    volumes=[*app_mount, bind(registry, "/alertmanager-teams.json")],
                    secrets=["APP_DB_PASSWORD", "APP_ADMIN_PASSWORD", "APP_OPERATOR_PASSWORD", "APP_MFA_KEY", "AGENT_TOKEN",
                             "ALERTMANAGER_TOKEN", "MANAGEMENT_TOKEN"],
                    ports=["127.0.0.1::8080", "127.0.0.1::9091"],
                    depends_on={"postgres":{"condition":"service_healthy"},"migrate":{"condition":"service_completed_successfully"}},
                    environment={"SPRING_PROFILES_ACTIVE":"prod", "APP_DB_URL":"jdbc:postgresql://postgres:5432/causelume",
                                 "APP_DB_USER":"causelume_app", "SPRING_FLYWAY_ENABLED":"false", "AGENT_URL":"http://agent:8091", "AGENT_MODE":"offline",
                                 "MANAGEMENT_SERVER_PORT":"9091", "SPRING_MAIL_HOST":"mail", "SPRING_MAIL_PORT":"1025",
                                 "APP_SMTP_FROM":"candidate@example.invalid", "ALERTMANAGER_REGISTRY_FILE":"/alertmanager-teams.json"}),
        "alertmanager": node(image=AM, volumes=[bind(alert, "/etc/alertmanager/alertmanager.yml")],
                             command=["--config.file=/etc/alertmanager/alertmanager.yml", "--cluster.listen-address="],
                             secrets=["ALERTMANAGER_TOKEN", "ALERTMANAGER_ALPHA_TOKEN", "ALERTMANAGER_BETA_TOKEN"], ports=["127.0.0.1::9093"]),
        "mail": node(image=MAIL, ports=["127.0.0.1::8025"])}}


def checked_image(container, expected=None):
    ref, image_id = subprocess.check_output(
        ["docker", "inspect", "--format", "{{.Config.Image}} {{.Image}}", container], text=True).split()
    if (expected and ref != expected) or (not expected and "@sha256:" not in ref):
        raise RuntimeError("Unexpected image reference for " + container)
    actual = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}", ref], text=True)
    if image_id != actual.strip():
        raise RuntimeError("Image changed for " + container)
    return ref


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, help="defaults to the current project versioned JAR")
    parser.add_argument("--runtime-image", default=RUNTIME, help="Java 21 runtime image. The mounted JAR supplies the application.")
    parser.add_argument("--agent-runtime", help="existing Python image with agent requirements; mount current source code")
    parser.add_argument("--app-image", help="run the application from a locally available OCI candidate or published reference")
    parser.add_argument("--agent-image", help="run the investigator from a locally available OCI candidate or published reference")
    parser.add_argument("--browser", action="store_true", help="include the real console using the installed Playwright browser")
    parser.add_argument("--v9-recovery", action="store_true", help="restore an encrypted v1.1.1 PostgreSQL backup and read it using the v1.1.1 image")
    parser.add_argument("--example-image", help="prebuilt image from deploy/observability/example")
    parser.add_argument("--backup-image", help="prebuilt image from deploy/backup; defaults to building the source")
    parser.add_argument("--image-receipt", type=Path, help="save pinned acceptance service references")
    args = parser.parse_args()
    if args.v9_recovery:
        args.app_image, args.agent_image = V9_APP, V9_AGENT
    if args.image_receipt and not all((args.app_image, args.agent_image, args.backup_image, args.example_image)):
        parser.error("--image-receipt requires all four prebuilt images")
    if not args.app_image:
        if args.jar is None:
            args.jar = candidate_jar(ROOT)
        if not args.jar.is_file():
            parser.error(f"build the candidate with mvn -f backend/pom.xml package first: {args.jar}")
    project = "causelume-candidate-" + uuid4().hex[:12]
    keys = {k: secrets.token_hex(24) for k in ("POSTGRES_PASSWORD", "APP_DB_PASSWORD", "APP_MIGRATOR_PASSWORD",
            "APP_ADMIN_PASSWORD", "APP_OPERATOR_PASSWORD", "AGENT_TOKEN", "ALERTMANAGER_TOKEN", "ALERTMANAGER_ALPHA_TOKEN",
            "ALERTMANAGER_BETA_TOKEN", "RESTIC_PASSWORD")}
    keys["APP_MFA_KEY"] = base64.b64encode(secrets.token_bytes(32)).decode()
    with tempfile.TemporaryDirectory(prefix=project) as directory:
        root = Path(directory)
        overlay = root / "candidate.json"
        config = manifest(root, args.jar, args.runtime_image, args.agent_runtime, args.backup_image, keys,
                          args.app_image, args.agent_image, args.v9_recovery)
        if args.v9_recovery:
            app = config["services"]["app"]
            config["services"]["restored-app"] = {**app, "profiles": ["recovery"], "ports": ["127.0.0.1::8080"],
                "depends_on": {"restore-postgres": {"condition": "service_healthy"}},
                "environment": {**app["environment"], "APP_DB_URL": "jdbc:postgresql://restore-postgres:5432/causelume"}}
        if args.example_image:
            config["services"]["example-service"] = {"image": args.example_image, "pull_policy": "never"}
        overlay.write_text(json.dumps(config))
        prom = root / "prometheus.yml"
        prom.write_text((OBS / "prometheus.yml").read_text().replace("10s", "1s").replace("4s", "900ms").replace(
            "service: example-service, environment: local", "service: example-service, environment: local, team: default") + """
  - job_name: team-contract
    metrics_path: /actuator/prometheus
    static_configs:
      - targets: ["example-service:8085"]
        labels: {service: team-twin, environment: prod, team: alpha}
      - targets: ["example-service:18085"]
        labels: {service: team-twin, environment: prod, team: beta}
""")
        env = {**os.environ, "CONTRACT_PROM_CONFIG": prom.as_posix(), "CONTRACT_MANAGEMENT_TOKEN": secrets.token_hex(24)}
        cmd = ["docker", "compose", "--env-file", os.devnull, "-p", project,
               "-f", str(OBS / "contract-compose.yml"), "-f", str(overlay)]
        def compose(*args):
            return subprocess.check_output([*cmd, *args], env=env, text=True, timeout=600).strip()
        def assert_runtime_permissions(service):
            # SQL executes with the real application role on both the fresh and restored databases.
            sql = """
                DO $checks$
                DECLARE command text;
                BEGIN
                    UPDATE public.tickets SET title=title WHERE false;
                    FOREACH command IN ARRAY ARRAY[
                        'INSERT INTO public.flyway_schema_history DEFAULT VALUES',
                        'UPDATE public.flyway_schema_history SET success=true WHERE false',
                        'DELETE FROM public.flyway_schema_history WHERE false',
                        'CREATE TABLE public.unexpected_ddl (id integer)'
                    ] LOOP
                        BEGIN
                            EXECUTE command;
                            RAISE EXCEPTION 'runtime unexpectedly allowed %', command;
                        EXCEPTION WHEN insufficient_privilege THEN NULL;
                        END;
                    END LOOP;
                END $checks$;
            """
            compose("exec", "-T", service, "sh", "-ec",
                    'export PGPASSWORD="$(cat /run/secrets/APP_DB_PASSWORD)"; '
                    'exec psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -U causelume_app -d causelume -c "$1"',
                    "check-privileges", sql)

        print(f"Candidate app image {args.app_image}" if args.app_image else
              f"Candidate JAR SHA256 {hashlib.sha256(args.jar.read_bytes()).hexdigest()}", flush=True)
        try:
            compose("up", "-d")
            if args.example_image:
                checked_image(compose("ps", "-q", "example-service"), args.example_image)
            if args.image_receipt:
                refs = {service: checked_image(compose("ps", "-q", service)) for service in
                        ("prometheus", "alertmanager", "loki", "alloy", "mail", "query-gateway", "postgres")}
                for service in ("app", "migrate", "agent"):
                    checked_image(compose("ps", "--all", "-q", service),
                                  args.agent_image if service == "agent" else args.app_image)
            rights = compose("exec", "-T", "postgres", "psql", "-U", "causelume_owner", "-d", "causelume", "-Atc",
                             "select current_setting('server_version_num')::integer/10000,rolsuper,rolcreatedb,"
                             "rolcreaterole,has_schema_privilege(rolname,'public','CREATE') "
                             "from pg_roles where rolname='causelume_app'")
            assert rights == "18|f|f|f|f", "unexpected PostgreSQL version or runtime privileges"
            compose("exec", "-T", "app", "sh", "-ec", "test ! -e /run/secrets/APP_MIGRATOR_PASSWORD")
            assert "Offline storage operation completed." in compose("logs", "migrate"), "dedicated migration did not complete"
            assert_runtime_permissions("postgres")
            def origin(service, port):
                return "http://" + compose("port", service, str(port))
            admin = exercise(origin, keys, env["CONTRACT_MANAGEMENT_TOKEN"], v9=args.v9_recovery)
            if not args.v9_recovery:
                invite = exercise_teams(origin, admin, keys, enrolled, wait_for, ROOT / "frontend/tests/live-teams.mjs" if args.browser else None)
                status = compose("exec", "-T", "postgres", "psql", "-U", "causelume_owner", "-d", "causelume", "-Atc",
                                 f"select mail_status from notifications where invite_id={int(invite)}")
                assert status == "CANCELLED", status
            compose("up", "-d", "--wait", "restore-postgres")
            if not args.backup_image:
                compose("build", "backup")
            run = ("run", "--rm", "-T")
            compose(*run, "--entrypoint", "restic", "backup", "--password-file", "/run/secrets/RESTIC_PASSWORD", "init")
            if args.image_receipt:
                refs["restore-postgres"] = checked_image(compose("ps", "-q", "restore-postgres"))
                backup = project + "-verified-backup"
                compose("run", "-T", "--name", backup, "backup")
                try:
                    checked_image(backup, args.backup_image)
                finally:
                    subprocess.run(["docker", "rm", "-v", backup], check=True)
                args.image_receipt.write_text(json.dumps(refs))
            else:
                compose(*run, "backup")
            compose(*run, "--entrypoint", "/usr/local/bin/restore-check", "backup")
            compose(*run, "--entrypoint", "sh", "backup", "-ec",
                    "cmp /config/agent/holmes-observations.yaml /restore/config/agent/holmes-observations.yaml && "
                    "cmp /config/agent/holmes-models.yaml /restore/config/agent/holmes-models.yaml && "
                    "cmp /config/sources.json /restore/config/sources.json && "
                    "cmp /config/secrets/APP_MFA_KEY /restore/config/secrets/APP_MFA_KEY && "
                    "test ! -e /work/causelume.dump && test ! -e /work/dump.sha256 && test ! -e /work/release.txt && "
                    "test -s /work/last-success && test \"$(cat /restore/work/release.txt)\" = candidate")
            assert_runtime_permissions("restore-postgres")
            restored = compose("exec", "-T", "restore-postgres", "sh", "-ec",
                               'export PGPASSWORD="$(cat /run/secrets/APP_DB_PASSWORD)"; '
                               'exec psql -h 127.0.0.1 -U causelume_app -d causelume -Atc "$1"', "sh",
                               "select pg_get_userbyid(relowner),has_table_privilege(current_user,'tickets','UPDATE'),"
                               "(select count(*) from tickets where status='CLOSED' and cause='Explicitly injected example fault') "
                               "from pg_class where oid='public.tickets'::regclass")
            assert restored == "causelume_migrator|t|1", "restored ownership, runtime privileges or incident data differ"
            if args.v9_recovery:
                schema = compose("exec", "-T", "restore-postgres", "psql", "-U", "causelume_owner", "-d", "causelume", "-Atc",
                                 "select version from flyway_schema_history order by installed_rank desc limit 1")
                assert schema == "9", schema
                compose("up", "-d", "restored-app")
                old = Client(origin("restored-app", 8080))
                wait_for("restored v1.1.1 image", lambda: ready(old.base + "/api/health"))
                old.call("/api/login", {"username": "admin", "password": keys["APP_ADMIN_PASSWORD"], "code": admin.recovery_code})
                assert old.call("/api/tickets/page?status=CLOSED")["total"] == 1
                print("PASS encrypted V9 PostgreSQL restore and authenticated read-back using v1.1.1", flush=True)
            else:
                status = compose("exec", "-T", "restore-postgres", "psql", "-U", "causelume_owner", "-d", "causelume", "-Atc",
                                 f"select mail_status from notifications where invite_id={int(invite)}")
                assert status == "CANCELLED", status
                print("PASS encrypted V10 restore includes closed incident and revoked collaboration", flush=True)
        finally:
            compose("--profile", "recovery", "down", "--volumes", "--remove-orphans", "--rmi", "local")


if __name__ == "__main__":
    main()
