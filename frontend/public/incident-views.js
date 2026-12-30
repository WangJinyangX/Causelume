import { button, esc, header, icon, label, navLink, panel, pill, sourceLabel, time } from "./views.js";

const signals = { min_up: "采集状态", requests: "请求增量", errors: "5xx 增量", mean_seconds: "平均响应（秒）" };

function sourceSamples(source) {
  const state = { ok: "有样本", empty: "无样本", error: "查询失败", pending: "等待窗口开始" };
  const samples = source.source === "prometheus"
    ? source.samples.map(sample => esc(signals[sample.signal] || sample.signal) + " " + esc(sample.value)).join(" · ")
    : source.samples.map(sample => [
        time(Number(BigInt(sample.timestampNs) / 1000000n)), esc(sample.kind || sample.level), esc(sample.event),
        sample.status ? "HTTP " + esc(sample.status) : "",
        sample.duration_ms != null ? esc(sample.duration_ms) + " ms" : "",
      ].filter(Boolean).join(" · ")).join("<br>");
  const missing = source.missingSignals?.map(signal => signals[signal] || signal).join("、");
  return '<li><span class="evidence-source">' + esc(sourceLabel(source.source)) + '</span><strong>　' +
    esc(state[source.status] || source.status) + (source.truncated ? " · 采样截断" : "") +
    (source.completeness === "partial" && !source.truncated && source.status === "ok" ? " · 证据不完整" : "") +
    '</strong>' + (source.error ? "<p>" + esc(source.error) + "</p>" : "") +
    (samples ? "<p>" + samples + "</p>" : "") +
    (missing ? '<p class="muted">缺失指标　' + esc(missing) + '</p>' : "") + "</li>";
}

function evidencePanel(r, sourceId) {
  const observations = Object.values(r.observations || {});
  const facts = r.evidence.filter(e => !e.source.startsWith("holmes:") &&
    !observations.some(source => source.source === e.source));
  const samples = observations.map(sourceSamples).join("") + facts.map(e =>
    '<li><span class="evidence-source">' + esc(e.source) + '</span><p>' + esc(e.detail) + '</p></li>').join("");
  const showRequested = r.requestedRange &&
    (r.requestedRange.start !== r.effectiveRange?.start || r.requestedRange.end !== r.effectiveRange?.end);
  return panel("现场证据",
    (sourceId === "checkout-demo" ? '<div class="snapshot">近期快照</div>' : "") +
    (showRequested ? '<div class="snapshot">请求范围 ' + time(r.requestedRange.start) + ' — ' + time(r.requestedRange.end) + '</div>' : "") +
    (r.windowStart ? '<div class="snapshot">' + (showRequested ? "实际查询范围 " : "查询范围 ") +
      time(r.windowStart) + ' — ' + time(r.windowEnd) + '</div>' : "") +
    '<ul class="evidence">' + (samples || "<li>未取得证据</li>") + "</ul>" +
    (r.sampledAt ? '<div class="snapshot">采样于 ' + time(r.sampledAt) + '</div>' : "") +
    (r.snapshotId ? '<div class="snapshot mono">快照 ' + esc(r.snapshotId) + '</div>' : ""),
    r.completeness ? pill(r.completeness) : "");
}

function toolRecord(r, billing) {
  const calls = r.evidence.filter(e => e.source.startsWith("holmes:"));
  const execution = {
    called: "模型已调用", offline: "离线模式，未调用模型", skipped_no_evidence: "无可用证据，已跳过模型",
  }[r.modelExecution];
  const coverage = [];
  if (calls.some(e => e.source === "holmes:frozen_metrics")) coverage.push("指标");
  if (calls.some(e => e.source === "holmes:frozen_logs")) coverage.push("日志");
  const usage = r.usage;
  return (execution || calls.length ? '<p class="execution">' +
    esc(execution || "模型执行状态未记录") +
    (r.modelExecution === "called" || calls.length ? " · 工具调用 " + calls.length + " 次 · " +
      (coverage.length ? "取回冻结" + coverage.join("和") : "未记录工具证据") : "") + '</p>' : "") +
    calls.map(e => '<details class="tool"><summary>' + esc(e.source) + ' · 查看原始返回</summary><pre>' +
      esc(e.detail) + '</pre></details>').join("") +
    (usage && (!r.modelExecution || r.modelExecution === "called") ?
      '<p class="snapshot">模型 ' + esc(usage.model || "未记录") + ' · 模板 ' + esc(usage.promptVersion || "未知") +
      ' · 输入 token ' + esc(usage.inputTokens ?? "未知") + ' · 输出 token ' + esc(usage.outputTokens ?? "未知") +
      ' · 估算 ' + esc(usage.estimatedCostUsd == null ? "未知" : "$" + usage.estimatedCostUsd) +
      (billing ? ' · 实际 ' + esc(billing.state === "SETTLED" ? "$" + billing.actualUsd : "待供应商核对") : "") + '</p>' : "");
}

function report(t, mode) {
  const r = t.result;
  const title = { offline: "离线规则推断", holmes: "HolmesGPT 模型推断", 模拟数据: "模拟诊断分析" }[mode] || "诊断分析";
  const warning = {
    partial: "证据不完整，请核对各数据源状态和实际查询范围。",
    empty: "本次查询未取得样本，请核对服务标签和时间范围。",
  }[r.completeness];
  return (warning || r.limitation ? '<p class="notice">' + esc([warning, r.limitation].filter(Boolean).join(" ")) + '</p>' : "") +
    '<section class="finding"><h2>' + icon("tasks") + title + ' · 可能原因</h2><p>' + esc(r.possibleCause) + '</p></section>' +
    '<div class="investigation">' + evidencePanel(r, r.sourceId ?? t.sourceId) +
    panel("分析与建议",
      '<div class="analysis"><section><h3>不确定性</h3><p>' + esc(r.uncertainty) +
      "</p></section><section><h3>处理建议（待人工确认）</h3><p>" +
      esc(r.recommendation) + "</p></section></div>") +
    "</div>" + toolRecord(r, t.modelBilling);
}

export function comparisonForm(tasks, older = false) {
  const ids = tasks.map(t => t.id).sort((a, b) => b - a);
  if (ids.length < 2 && !older) return "";
  const options = selected => ids.map(id =>
    '<option value="' + id + '"' + (id === selected ? " selected" : "") + '>调查 #' + id + '</option>').join("");
  return '<form data-compare><label>前窗<select name="before">' + options(ids[1]) +
    '</select></label><label>后窗<select name="after">' + options(ids[0]) +
    '</select></label><button type="submit"' + (ids.length < 2 ? " disabled" : "") + '>对照冻结证据</button>' +
    (older ? '<button type="button">加载更早的成功调查</button><p role="status"></p>' : "") + '</form>';
}

function comparisonPage({ before, after, comparable, reasons, deltas }) {
  const column = (task, title) => {
    const r = task.result;
    const scope = [r.team, r.service, r.environment, r.sourceId].filter(Boolean).join(" / ");
    return '<div><h2>' + title + ' · ' + navLink("tasks/" + task.id, "调查 #" + task.id) +
      '</h2><p class="task-context">' + esc(scope) + '</p>' + evidencePanel(r, r.sourceId) +
      (r.limitation ? '<p class="notice">' + esc(r.limitation) + '</p>' : "") +
      '<div class="panel analysis"><section><h3>可能原因</h3><p>' + esc(r.possibleCause) +
      '</p></section><section><h3>不确定性</h3><p>' + esc(r.uncertainty) +
      '</p></section><section><h3>处理建议</h3><p>' + esc(r.recommendation) + '</p></section></div>' +
      toolRecord(r, task.modelBilling) + '</div>';
  };
  const changes = comparable ? '<div class="task-meta">' + Object.entries(signals).map(([key, label]) =>
    '<span>' + label + ' <strong>' + (deltas[key] > 0 ? "+" : "") +
    (key === "min_up" && deltas[key] === 0 ? "不变" : esc(deltas[key])) + '</strong></span>').join("") +
    '</div>' : '<ul>' + reasons.map(reason => '<li>' + esc(reason) + '</li>').join("") + '</ul>';
  return navLink("tickets/" + before.ticketId, "工单 #" + before.ticketId) +
    header("冻结证据对照", navLink("tasks/" + after.id + "?after=" + before.id, "交换前后窗")) +
    panel(comparable ? "可比 · 后窗减前窗" : "不可比 · 仅并排查看", '<div class="pad">' + changes +
      '<p>指标变化不能确认恢复。请核对实际请求，并在工单中人工验证。</p></div>') +
    '<div class="investigation comparison">' + column(before, "前窗") + column(after, "后窗") + '</div>';
}

export function taskDetail(t, { tickets, admin, actorId, teamNames, comparison }) {
  if (comparison) return comparisonPage(comparison);
  const ticket = tickets[0];
  const r = t.result;
  const mode = t.mode ?? r?.mode;
  const team = teamNames.get(ticket.teamId) ?? r?.team ?? t.teamLabel;
  const context = [team, r?.service, r?.environment, r?.sourceId ?? t.sourceId].filter(Boolean);
  const pending = ["PENDING", "RUNNING"].includes(t.status);
  const duration = t.startedAt && t.finishedAt ?
    "耗时 " + ((Date.parse(t.finishedAt) - Date.parse(t.startedAt)) / 1000).toFixed(2) + " 秒" : "";
  const events = [["创建", t.createdAt], ["开始", t.startedAt], ["结束", t.finishedAt]]
    .filter(([, date]) => date)
    .map(([name, date]) => "<time>" + name + " " + time(date) + "</time>").join("");
  const feedback = t.feedback
    ? (t.feedbackRating ? pill(t.feedbackRating) : "") + "<p>" + esc(t.feedback) + "</p>"
    : '<p class="muted">暂无人工反馈</p>';
  const canComment = !t.feedback && ["SUCCEEDED", "FAILED"].includes(t.status) &&
    (admin || actorId === ticket.assigneeId);
  return (
    (ticket.collaboration ? navLink("collaboration/" + ticket.id, "返回协作工单") : navLink("tasks", "返回任务列表")) +
    header("调查 #" + t.id, button("refresh", "刷新状态")) +
    '<div class="task-meta">' + pill(t.status) + (mode ? "<span>" + esc(label(mode)) + "</span>" : "") +
    (duration ? '<span>' + duration + '</span>' : "") +
    navLink("tickets/" + t.ticketId, "工单 #" + t.ticketId) + '</div>' +
    (context.length ? '<p class="task-context">' + esc(context.join(" / ")) + '</p>' : "") +
    '<div class="stage-times">' + events + '</div>' +
    (t.error ? '<div class="retry error"><strong>' + esc(t.errorCode || "调查失败") + "</strong><p>" +
      esc(t.error) + "</p></div>" : "") +
    (pending ? '<p class="progress">正在等待调查结果，每 5 秒更新一次。</p>' : "") +
    (r ? report(t, mode) : "") +
    (!ticket.collaboration && !pending ? panel("人工反馈", '<div class="pad">' + feedback + "</div>",
      canComment ? button("feedback", "填写反馈") : "") : "")
  );
}

function ticketActions(t, { actorId, admin, managesTicket, invites }, related) {
  const next = { OPEN: "ASSIGN", ASSIGNED: "START", PROCESSING: "VERIFY", VERIFIED: "CLOSE" }[t.status];
  const manager = admin || managesTicket;
  const owner = actorId === t.assigneeId;
  const canInvestigate = ["ASSIGNED", "PROCESSING"].includes(t.status) && (admin || owner) &&
    !related.some(task => ["PENDING", "RUNNING"].includes(task.status));
  const investigateFirst = canInvestigate && t.status === "PROCESSING" && !related.length;
  const advance = next && (manager || (next !== "ASSIGN" && owner)) ?
    button("action:" + next, label(next), !investigateFirst) : "";
  const investigate = canInvestigate ? button("investigate", "发起调查", investigateFirst) : "";
  let more = "";
  if (manager && t.status === "ASSIGNED") more += button("action:ASSIGN", "改派");
  if (manager && ["PROCESSING", "VERIFIED"].includes(t.status)) more += button("action:REASSIGN", "转派工单");
  if (invites && next) {
    more += button("collabNote", "添加协作留言");
    if (owner) more += button("invite", "邀请跨团队协作");
  }
  if (manager || owner) {
    if (next) more += button("priority", "优先级");
    if (t.status === "CLOSED") more += button("reopen", "重新打开");
  }
  if (admin || owner) {
    more += button("improvement", "改进事项");
    more += button("export", "导出复盘");
  }
  return (investigateFirst ? investigate + advance : advance + investigate) +
    (next ? button("action:NOTE", "添加记录") : "") +
    (more ? '<details class="more"><summary>更多操作</summary><div>' + more + '</div></details>' : "");
}

function progress(status) {
  const steps = [["OPEN", "建单"], ["ASSIGNED", "分派"], ["PROCESSING", "处理"],
    ["VERIFIED", "验证"], ["CLOSED", "关闭"]];
  const current = steps.findIndex(([code]) => code === status);
  return '<ol class="steps" aria-label="工单进度">' + steps.map(([code, text], i) =>
    "<li" + (code === status ? ' aria-current="step"' : i < current ? ' class="done"' : "") +
    '><span>' + (i < current ? "✓" : i + 1) + "</span>" + text + "</li>").join("") + "</ol>";
}

function history(t, params) {
  const timeline = t.timeline.map(e =>
    "<li><strong>" + esc(label(e.action)) + "</strong>　" + esc(e.actor) +
    (e.outcome ? "　" + pill(e.outcome) : "") + "<p>" + esc(e.note) + "</p><time>" +
    time(e.createdAt) + "</time></li>").join("");
  const current = Number(params.get("timelinePage") || 1);
  const earlier = current * 50 < t.timelineTotal;
  return panel("处理时间线", '<div class="pad"><ol class="timeline">' + timeline + '</ol>' +
    (earlier ? navLink("tickets/" + t.id + "?timelinePage=" + (current + 1), "更早处理记录") : "") +
    (current > 1 ? " " + navLink("tickets/" + t.id, "最新记录") : "") + '</div>');
}

function review(t) {
  if (!t.review) return "";
  return panel(t.status === "CLOSED" ? "关闭复盘" : "上次关闭复盘",
    '<div class="pad"><p>复盘记录　' + esc(t.review) + '</p>' +
    (t.impact ? '<h3>影响范围</h3><p>' + esc(t.impact) + '</p><p>发生 ' + time(t.incidentStartedAt) +
      ' · 恢复 ' + time(t.incidentEndedAt) + '</p><h3>原因</h3><p>' + esc(t.cause) +
      '</p><h3>不确定性</h3><p>' + esc(t.uncertainty) + '</p>' : "") + "</div>");
}

function improvements(t, { users, actorId, admin, managesTicket, invites }) {
  const owner = admin || actorId === t.assigneeId;
  const rows = (t.improvements || []).map(item => {
    const done = item.status === "DONE";
    const person = users.find(user => user.id === item.ownerId)?.username || item.ownerId || "待交接";
    return '<div class="improvement" id="improvement-' + item.id + '" tabindex="-1"><strong>' + esc(item.title) +
      '</strong><p>' + (done ? "已完成" : "待完成") + ' · 负责人 ' + esc(person) + ' · 截止 ' + esc(item.dueDate) + '</p>' +
      (!done && (owner || managesTicket) && invites ? button("improvementAssign:" + item.id, "交接") : "") +
      (!done && (owner || actorId === item.ownerId) ? button("improvementDone:" + item.id, "标记完成") : "") + '</div>';
  });
  return panel("改进事项", rows.length ? '<div class="pad stack">' + rows.join("") + '</div>' :
    '<p class="empty">暂无改进事项</p>');
}

export function detail(t, data) {
  const { users, services, tasks, relatedTotal, params, invites, teamNames } = data;
  const related = tasks.filter(task => task.ticketId === t.id);
  const assignee = users.find(user => user.id === t.assigneeId);
  const service = services.find(s => s.id === t.serviceId);
  const origin = [teamNames.get(t.teamId), service?.name, service?.environment].filter(Boolean).join(" / ");
  const facts = '<div class="ticket-facts">' + pill(t.status) +
    '<strong class="priority ' + esc(t.priority) + '">' + esc(t.priority) + '</strong>' +
    '<strong>' + esc(origin) + '</strong><span>处理人　' +
    esc(assignee?.username || (t.assigneeId ? "#" + t.assigneeId : "待分派")) +
    (assignee?.active === false ? "（已停用）" : "") + '</span><span>恢复验证　' +
    esc(label(t.verification) || "尚未记录") + '</span>' +
    (t.alertId ? '<span>源告警 #' + t.alertId + '</span>' : "") +
    '<time>创建于 ' + time(t.createdAt) + '</time>' +
    (t.runbook ? '<a href="' + esc(t.runbook) + '" target="_blank" rel="noopener noreferrer">打开运行手册</a>' : "") +
    '</div>';
  const investigations = related.map((task, index) =>
    '<div><div class="task-meta">' + navLink("tasks/" + task.id, "调查 #" + task.id) +
    pill(task.status) + '</div>' + (!index && task.summary ? '<p>' + esc(task.summary) + '</p>' : "") + '</div>').join("");
  return (
    navLink("tickets", "返回工单列表") +
    header("#" + t.id + "　" + t.title, ticketActions(t, data, related)) +
    '<section class="panel" aria-label="工单信息">' + facts + progress(t.status) + '</section>' +
    '<div class="ticket-layout"><div>' + review(t) + history(t, params) + '</div><div class="ticket-aside">' +
    panel("关联调查", '<div class="pad stack">' +
      (data.demo ? "" : comparisonForm(related.filter(t => t.status === "SUCCEEDED"), relatedTotal > related.length)) +
      (investigations || "暂无调查任务") + '</div>',
      relatedTotal > related.length ? navLink("tasks?ticketId=" + t.id, "查看全部 " + relatedTotal + " 项") : "") +
    (invites?.length ? panel("跨团队协作者", '<div class="pad">' + invites.map(invite =>
      '<p>' + esc(invite.username) + ' ' + button("inviteRevoke:" + invite.id, "撤销邀请") + '</p>').join("") + '</div>') : "") +
    improvements(t, data) + "</div></div>"
  );
}
