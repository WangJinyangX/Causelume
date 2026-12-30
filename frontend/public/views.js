export const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const paths = {
  brand: "M3 15h4l3-10 4 15 3-11 2 6h2",
  overview: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  services: "M3 4h18v6H3z M3 14h18v6H3z M6 7h1 M6 17h1",
  alerts: "M12 3 2 21h20z M12 9v5 M12 17h.01",
  tickets: "M5 3h14v18H5z M8 8h8 M8 12h8 M8 16h4",
  collaboration: "M3 5h18v11H9l-4 4v-4H3z M7 9h10 M7 12h6",
  teams: "M3 20v-2a4 4 0 0 1 8 0v2 M7 11a3 3 0 1 1 0-6 3 3 0 0 1 0 6 M14 20v-2a4 4 0 0 1 7 0v2 M17 11a3 3 0 1 1 0-6 3 3 0 0 1 0 6",
  tasks: "M4 12h5l3-8 3 16 3-8h3",
  notifications: "M5 17h14l-2-3V8a5 5 0 0 0-10 0v6z M10 20h4",
  budget: "M3 5h18v15H3z M3 9h18 M15 13h3",
  improvements: "M4 4h16v16H4z M8 12l3 3 5-6",
  recovery: "M4 5h16v14H4z M8 9h8 M8 14h4 M15 15l2 2 3-4",
  account: "M12 3 3 7v6c0 5 9 8 9 8s9-3 9-8V7z M9 12l2 2 4-4",
  users:
    "M5 20v-2a5 5 0 0 1 10 0v2 M14 6a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M17 4a4 4 0 0 1 0 8 M18 15a4 4 0 0 1 3 4",
};
export const icon = (n) =>
  '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="' +
  paths[n] +
  '"/></svg>';
export const brand =
  '<div class="brand"><span class="mark">' +
  icon("brand") +
  "</span>Causelume</div>";
export const pages = {
  overview: "值班工作台",
  alerts: "告警中心",
  tickets: "事件与工单",
  tasks: "Agent 调查",
  collaboration: "协作工单",
  improvements: "我的改进事项",
  notifications: "通知中心",
  services: "服务与资源",
  teams: "团队管理",
  users: "用户管理",
  budget: "模型预算",
  recovery: "备份与恢复",
  account: "账户安全",
};
const labels = {
  OPEN: "待分派",
  ASSIGNED: "已分派",
  PROCESSING: "处理中",
  VERIFIED: "已验证 · 待关闭",
  CLOSED: "已关闭",
  PENDING: "等待调查",
  RUNNING: "调查中",
  SUCCEEDED: "已完成",
  FAILED: "失败",
  CRITICAL: "严重",
  WARNING: "警告",
  INFO: "提示",
  ASSIGN: "分派",
  REASSIGN: "转派工单",
  START: "开始处理",
  VERIFY: "验证恢复",
  CLOSE: "关闭并复盘",
  NOTE: "添加记录",
  PRIORITY: "调整优先级",
  REOPEN: "重新打开",
  ALERT_FIRING: "监控告警",
  ALERT_RESOLVED: "监控已恢复",
  MEMBER_HANDOVER: "成员交接",
  COLLAB_NOTE: "协作留言",
  ADD_ITEM: "新增改进事项",
  UPDATE_ITEM: "更新改进事项",
  ASSIGN_ITEM: "交接改进事项",
  PASSED: "通过",
  UNKNOWN: "尚未确认",
  FIRING: "发生中",
  RESOLVED: "已恢复",
  HELPFUL: "有帮助",
  PARTIAL: "部分正确",
  UNHELPFUL: "无帮助",
  complete: "证据完整",
  partial: "证据不完整",
  empty: "无样本",
  CREATE: "创建",
  ADMIN: "管理员",
  OPERATOR: "运维人员",
  offline: "离线规则 · 无模型调用",
  holmes: "HolmesGPT 模型调查",
  QUEUED: "排队中",
};
export const label = (v) => labels[v] ?? v;
export const pill = (v) =>
  '<span class="badge ' + esc(v) + '">' + esc(label(v)) + "</span>";
export const time = (v) =>
  v ? esc(new Date(v).toLocaleString("zh-CN", { hour12: false })) : "—";
export const button = (op, name, primary = false) =>
  '<button data-op="' +
  op +
  '" class="' +
  (primary ? "primary" : "") +
  '">' +
  name +
  "</button>";
export const header = (title, actions = "") =>
  '<div class="head"><h1>' +
  esc(title) +
  '</h1><div class="actions">' +
  actions +
  "</div></div>";
export const panel = (title, body, link = "") =>
  '<section class="panel"><div class="panel-head"><h2>' +
  esc(title) +
  "</h2>" +
  link +
  "</div>" +
  body +
  "</section>";
function table(headers, rows) {
  if (!rows.length) return '<div class="empty">暂无记录</div>';
  return (
    '<div class="scroll" tabindex="0" aria-label="数据表格"><table><thead><tr>' +
    headers.map((h) => "<th>" + h + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (cells) =>
          "<tr>" +
          cells
            .map(
              (c, i) =>
                '<td data-field="' + esc(headers[i]) + '" class="' + (i === 1 ? "wrap" : "") + '">' + c + "</td>",
            )
            .join("") +
          "</tr>",
      )
      .join("") +
    "</tbody></table></div>"
  );
}
function namedService({ serviceName, name, teamId }, teamNames) {
  const team = teamNames.get(teamId);
  const service = serviceName ?? name;
  return team && teamNames.size > 1 ? service + " · " + team : service;
}
function ticketTable(tickets, teamNames) {
  return table(
    ["工单", "关联服务", "状态"],
    tickets.map((t) => [
      '<div class="record"><small>工单 #' +
        t.id +
        '</small><a href="#tickets/' +
        t.id +
        '">' +
        esc(t.title) +
        "</a></div>",
      '<span class="resource">' + esc(namedService(t, teamNames)) + "</span>",
      pill(t.status),
    ]),
  );
}
const workLabels = { mine: "我的待处理", unassigned: "待派工或交接", recovery: "待验证恢复" };
const sourceLabels = { prometheus: "Prometheus", loki: "Loki", skywalking: "SkyWalking", checkout: "checkout" };
export const sourceLabel = (source) => sourceLabels[source] || source;
export const navLink = (page, title) =>
  '<a href="#' + esc(page) + '">' + esc(title) + " →</a>";
const metric = (num, title, href, key) =>
  '<a class="metric metric-' +
  key +
  '" href="#' +
  href +
  '"><span>' +
  icon(key) +
  esc(title) +
  "</span><strong>" +
  num +
  "</strong></a>";
function latestReport(task, teamNames) {
  if (!task) return '<p class="empty">尚无调查报告。到已分派或处理中的工单发起只读调查。</p>';
  const coverage = task.completeness ? label(task.completeness) : "";
  const mode = task.modelExecution === "skipped_no_evidence" ? "无可用证据，已跳过模型" : label(task.mode);
  return '<div class="report-body"><div class="task-meta"><strong>' + esc(namedService(task, teamNames)) +
    '</strong><time>' + time(task.finishedAt) + '</time></div><h3>' +
    '<a href="#tasks/' + task.id + '">' + esc(task.ticketTitle) + '</a></h3>' +
    (task.summary ? '<p>' + esc(task.summary) + '</p>' : "") +
    '<footer><span>' + esc([mode, coverage].filter(Boolean).join(" · ")) + '</span>' +
    navLink("tasks/" + task.id, "核对证据") + '</footer></div>';
}
function lifecycle(a) {
  return a.lifecycleStatus ? pill(a.lifecycleStatus) : "已记录";
}
export function overview({ summary: s, teamNames }) {
  const counts = s.taskCounts;
  const states = ["PENDING", "RUNNING", "SUCCEEDED", "FAILED"];
  const total = states.reduce((sum, key) => sum + counts[key], 0);
  const distribution = total
    ? '<div class="distribution"><span>调查状态分布 · 共 ' +
      total +
      ' 项</span><div class="track" aria-hidden="true">' +
      states
        .filter((key) => counts[key] > 0)
        .map(
          (key) =>
            '<i class="' +
            key +
            '" data-count="' +
            Number(counts[key]) +
            '"></i>',
        )
        .join("") +
      "</div></div>"
    : '<p class="empty">尚无调查任务</p>';
  const taskStates = states
    .map(
      (key) =>
        '<a class="count-line" href="#tasks?status=' +
        key +
        '">' +
        pill(key) +
        "<strong>" +
        counts[key] +
        " 项</strong></a>",
    )
    .join("");
  const alarms = s.recentAlerts
    .map(
      (a) =>
        "<li>" +
        pill(a.severity) +
        "<div><strong>" +
        esc(a.title) +
        "</strong><small>" +
        esc(namedService(a, teamNames)) +
        " · " + esc(a.source) +
        "</small></div>" + lifecycle(a) + "<time>" +
        time(a.occurredAt) +
        "</time></li>",
    )
    .join("");
  const work = Object.entries(workLabels).map(([scope, title]) => {
    const result = s.workItems[scope];
    const items = result.items.map(t =>
      '<li><span class="priority ' + esc(t.priority) + '">' + esc(t.priority) + '</span>' +
      '<a href="#tickets/' + t.id + '">' + esc(t.title) + '</a>' +
      '<small>' + esc(namedService(t, teamNames)) + '</small></li>').join("");
    return '<section class="work-group"><h3>' + title + ' <strong>' + result.total + '</strong></h3>' +
      '<a href="#tickets?scope=' + scope + '" aria-label="查看全部' + title + '">查看全部 →</a>' +
      (items ? '<ul class="work-list">' + items + '</ul>' : '<p class="muted">暂无待办</p>') +
      '</section>';
  }).join("");
  return (
    header(pages.overview, button("newTicket", "＋ 创建工单", true)) +
    '<div class="metrics">' +
    metric(s.openTickets, "未关闭工单", "tickets?scope=open", "tickets") +
    metric(s.activeCriticalAlerts, "当前严重告警", "alerts?severity=CRITICAL&amp;lifecycle=FIRING", "alerts") +
    metric(s.activeTasks, "排队与调查中", "tasks?scope=active", "tasks") +
    metric(s.services, "已登记服务", "services", "services") +
    "</div>" +
    '<div class="dashboard"><div class="duty">' +
    panel("优先处理", work, navLink("improvements", "查看改进事项")) +
    panel("近期工单", ticketTable(s.recentTickets, teamNames), navLink("tickets", "工单列表")) +
    '</div><div class="insights"><div class="latest-report">' +
    panel("最新 Agent 调查", latestReport(s.latestTask, teamNames), icon("tasks")) +
    '</div>' +
    panel("调查队列", distribution + '<div class="queue">' + taskStates + "</div>",
      navLink("tasks", "查看调查")) +
    panel("近期告警", alarms ? '<ul class="alerts-feed">' + alarms + "</ul>" :
      '<p class="empty">暂无告警</p>', navLink("alerts?severity=CRITICAL", "历史严重告警 · " + s.criticalAlerts)) +
    "</div></div>"
  );
}
function selectFilter(key, title, choices, params) {
  const options = choices
    .map(
      ([value, text]) =>
        '<option value="' +
        esc(value) +
        '" ' +
        (String(value) === params.get(key) ? "selected" : "") +
        ">" +
        esc(text) +
        "</option>",
    )
    .join("");
  return (
    "<label>" +
    title +
    '<select name="' +
    key +
    '"><option value="">全部</option>' +
    options +
    "</select></label>"
  );
}
const enumOptions = (keys) => keys.map((k) => [k, label(k)]);
function filters(group, data) {
  const { services, users, params, teamNames } = data;
  const scope = params.get("scope");
  const fields = [];
  if (group === "tickets")
    fields.push(
      '<label>工单搜索<input name="q" aria-label="搜索工单" placeholder="标题或编号" value="' +
        esc(params.get("q")) +
        '"></label>',
    );
  if (services)
    fields.push(
      selectFilter(
        "serviceId",
        "关联服务",
        services.map((s) => [s.id, namedService(s, teamNames)]),
        params,
      ),
    );
  if (group === "tickets") {
    fields.push(
      selectFilter(
        "status",
        "工单状态",
        enumOptions(scope === "mine" ? ["ASSIGNED", "PROCESSING", "VERIFIED"] :
          scope === "recovery" ? ["OPEN", "ASSIGNED", "PROCESSING"] :
          scope ? ["OPEN", "ASSIGNED", "PROCESSING", "VERIFIED"] :
          ["OPEN", "ASSIGNED", "PROCESSING", "VERIFIED", "CLOSED"]),
        params,
      ),
    );
    fields.push(selectFilter("priority", "优先级", enumOptions(["P1", "P2", "P3", "P4"]), params));
    if (scope !== "mine") fields.push(
      selectFilter(
        "assigneeId",
        "处理人",
        users.map((u) => [u.id, u.username]),
        params,
      ),
    );
  }
  if (group === "alerts")
    fields.push(
      selectFilter("lifecycle", "监控状态", enumOptions(["FIRING", "RESOLVED"]), params),
      selectFilter(
        "severity",
        "严重级别",
        enumOptions(["CRITICAL", "WARNING", "INFO"]),
        params,
      ),
    );
  if (group === "tasks")
    fields.push(
      selectFilter(
        "status",
        "任务状态",
        enumOptions(scope === "active" ? ["PENDING", "RUNNING"] : ["PENDING", "RUNNING", "SUCCEEDED", "FAILED"]),
        params,
      ),
    );
  return (
    '<form class="filters" data-filter>' +
    fields.join("") +
    "<button>筛选</button>" +
    navLink(group + (["tickets", "tasks"].includes(group) && params.has("scope")
      ? "?scope=" + encodeURIComponent(params.get("scope")) : ""), "清除筛选") +
    "</form>"
  );
}
function pagination(group, { page: p, params }) {
  const totalPages = Math.max(1, Math.ceil(p.total / p.size));
  function link(num, text) {
    if (num < 1 || num > totalPages)
      return '<span aria-disabled="true">' + text + "</span>";
    const q = new URLSearchParams(params);
    q.set("page", num);
    return '<a href="#' + group + "?" + esc(q) + '">' + text + "</a>";
  }
  return (
    '<div class="pagination"><span>共 ' +
    p.total +
    " 条</span><span>" +
    link(p.page - 1, "上一页") +
    "　" +
    p.page +
    " / " +
    totalPages +
    "　" +
    link(p.page + 1, "下一页") +
    "</span></div>"
  );
}
export function ticketsPage(data) {
  const rows = data.page.items.map((t) => [
    '<div class="record"><small>工单 #' +
      t.id +
      '</small><a href="#tickets/' +
      t.id +
      '">' +
      esc(t.title) +
      "</a></div>",
    esc(namedService(t, data.teamNames)),
    esc(t.priority),
    pill(t.status),
    esc(t.assigneeName || "待分派"),
    time(t.createdAt),
  ]);
  return (
    header(data.params.get("scope") === "open" ? "未关闭工单" : workLabels[data.params.get("scope")] || pages.tickets,
      (data.params.has("scope") ? navLink("tickets", "全部工单") + " " : "") +
      button("newTicket", "＋ 创建工单", true)) +
    filters("tickets", data) +
    panel(
      "工单列表",
      table(["事件标题", "关联服务", "优先级", "状态", "处理人", "创建时间"], rows) +
        pagination("tickets", data),
    )
  );
}
export function improvementsPage(data) {
  const today = new Date();
  const localDate = new Date(today.getTime() - today.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  const done = data.params.get("status") === "DONE";
  const rows = data.page.items.map(item => [
    '<a href="#tickets/' + item.ticketId + '?improvementId=' + item.id + '">' + esc(item.title) + '</a>',
    esc(item.ticketTitle),
    esc(item.dueDate),
    item.status === "DONE" ? "已完成" : item.dueDate < localDate ? "已逾期" : "待完成",
  ]);
  return header(pages.improvements, navLink(done ? "improvements" : "improvements?status=DONE",
    done ? "查看未完成" : "查看已完成")) +
    panel(done ? "已完成" : "未完成",
      table(["事项", "原工单", "截止日期", "状态"], rows) + pagination("improvements", data));
}
export function servicesPage({ services, admin, managers, teamNames }) {
  return (
    header(
      pages.services,
      admin || managers?.size ? button("newService", "＋ 添加服务", true) : "",
    ) +
    (services.length
      ? '<div class="grid">' +
        services
          .map(
            (s) =>
              '<article class="item">' +
              icon("services") +
              '<p class="mono"><strong>' +
              esc(s.name) +
              "</strong></p><p>" +
              esc(s.description) +
              '</p><p class="muted">' +
              esc(s.resource) +
              "</p>" +
              (s.sourceId && s.sourceId !== "checkout-demo"
                ? navLink("tasks?serviceId=" + s.id, "查看观测调查")
                : s.name === "checkout" ? navLink("services/" + s.id, "查看日志与指标") : "") +
              (teamNames?.size > 1 ? '<p>' + esc(teamNames.get(s.teamId)) + '</p>' : "") +
              (admin || managers?.has(s.teamId) ? '<p>' + button("serviceEdit:" + s.id, "编辑") + button("sourceCheck:" + s.id, "连接检测") +
              (s.maintenanceUntil ? button("maintenanceEnd:" + s.id, "结束静默") : button("maintenance:" + s.id, "维护静默")) + '</p>' : "") +
              '<p>' + esc(s.environment || "default") + " · " + (s.active === false ? "已停用" : "启用") + '</p></article>',
          )
          .join("") +
        "</div>"
      : '<p class="empty">暂无服务</p>')
  );
}
export function observations(service, metrics, logs) {
  return (
    navLink("services", "返回服务列表") +
    header(service.name, button("refresh", "刷新读数")) +
    panel(
      "请求指标",
      '<div class="pad"><p>采样时间　' +
        time(metrics.observedAt) +
        "</p><p>最近请求　" +
        esc(metrics.requests) +
        "　　错误请求　" +
        esc(metrics.errors) +
        "</p></div>",
    ) +
    panel(
      "请求日志",
      table(
        ["时间", "事件", "HTTP 状态", "请求 ID"],
        logs.entries.map((row) => [
          time(row.at),
          esc(row.event),
          esc(row.status),
          esc(row.id),
        ]),
      ),
    )
  );
}
export function alertsPage(data) {
  const rows = data.page.items.map((a) => [
    pill(a.severity),
    esc(a.title),
    esc(namedService(a, data.teamNames)),
    esc(a.source),
    time(a.occurredAt),
    lifecycle(a) + (a.resolvedAt ? " · " + time(a.resolvedAt) : ""),
    a.ticketId
      ? navLink("tickets/" + a.ticketId, "#" + a.ticketId)
      : button("fromAlert:" + a.id, "创建工单"),
  ]);
  return (
    header(pages.alerts, button("newAlert", "＋ 录入告警", true)) +
    filters("alerts", data) +
    panel(
      "告警记录",
      table(
        ["级别", "告警标题", "服务", "来源", "发生时间", "监控恢复", "关联工单"],
        rows,
      ) + pagination("alerts", data),
    )
  );
}
export const usersPage = ({ users, admin, audit }) =>
  admin
    ? header(pages.users, button("newUser", "＋ 添加用户", true) + button("retention", "历史保留预览")) +
      panel(
        "成员名单",
        table(
          ["编号", "账号", "角色", "状态", "管理"],
          users.map((u) => [u.id, esc(u.username), esc(label(u.role)), u.active === false ? "停用" : "启用", button("userStatus:" + u.id, u.active === false ? "启用" : "停用") + button("userPassword:" + u.id, "重置密码")]),
        ),
      ) +
      (audit
        ? panel(
            "操作审计",
            table(
              ["操作者", "操作（最近 100 条）", "对象编号", "发生时间"],
              audit.map((entry) => [
                esc(entry.actor),
                esc(entry.action),
                esc(entry.targetId),
                time(entry.createdAt),
              ]),
            ),
          )
        : "")
    : header(pages.users) +
      '<div class="retry"><strong>权限不足</strong><p>此页面仅对管理员开放。</p></div>';
export function taskRows(data) {
  const rows = data.page.items.map((t) => [
    '<div class="record"><small>' +
      esc(namedService(t, data.teamNames)) +
      "</small>" +
      navLink("tasks/" + t.id, "调查 #" + t.id) +
      "</div>",
    '<div class="record">' +
      navLink("tickets/" + t.ticketId, "工单 #" + t.ticketId) +
      "<small>" +
      esc(t.ticketTitle) +
      "</small></div>",
    pill(t.status),
    '<span class="task-summary">' +
      esc(t.summary || t.errorCode || "—") +
      "</span>",
    time(t.createdAt),
  ]);
  return (
    table(["调查任务", "关联工单", "任务状态", "摘要", "创建时间"], rows) +
    pagination("tasks", data)
  );
}
export function tasksPage(data) {
  return (
    header(data.params.has("scope") ? "排队与调查中" : pages.tasks,
      (data.params.has("scope") ? navLink("tasks", "全部调查") : "") + button("refresh", "刷新状态")) +
    filters("tasks", data) +
    panel("调查任务", '<div id="task-list">' + taskRows(data) + "</div>")
  );
}
