import { loadView, sameViewActor } from "./view-loader.js";
import { productAction, notificationsPage, budgetPage, recoveryPage } from "./product.js";
import { accountPage, accountAction, clearAccountSecrets } from "./account.js";
import { teamsPage, collaborationPage, teamAction } from "./teams.js";
import { demo, request as apiRequest, exportTicket } from "./api.js";
import {
  esc,
  brand,
  pages,
  icon,
  label,
  overview,
  ticketsPage,
  servicesPage,
  observations,
  alertsPage,
  usersPage,
  tasksPage,
  taskRows,
  improvementsPage,
} from "./views.js";
import { detail, taskDetail } from "./incident-views.js";
const root = document.querySelector("#app"),
  dialog = document.querySelector("#dialog");
let me,
  data,
  ticket,
  task,
  activeTeam,
  teams = [],
  epoch = 0,
  session = 0;

function endSession() {
  session++;
  clearAccountSecrets();
  me = data = ticket = task = null;
  activeTeam = null;
  teams = [];
  if (dialog.open) dialog.close();
  dialog.replaceChildren();
  document.querySelectorAll(".write-notice").forEach(notice => notice.remove());
  void render();
}

async function request(path, body) {
  const started = session;
  try {
    return await apiRequest(path, body);
  } catch (err) {
    if (err.status === 401 && me && started === session && path !== "/login")
      endSession();
    throw err;
  }
}
const mode = () =>
  '<span class="mode ' +
  (demo ? "warning" : "") +
  '">' +
  (demo ? "模拟数据" : "业务工作区") +
  "</span>";
function login() {
  root.innerHTML =
    '<div class="login"><section class="login-art">' +
    brand +
    '<svg class="diagram" viewBox="0 0 320 135" aria-hidden="true"><g stroke="#557d70"><path d="M0 70h65l35-38h95l33 38h92M65 70l35 38h95l33-38M100 32v76m95-76v76"/></g><path stroke="#9ce8b6" stroke-width="3" d="M0 70h65l35-38h95l33 38h92"/><g fill="#a4eac1" stroke="#102f30" stroke-width="4"><circle cx="65" cy="70" r="7"/><circle cx="100" cy="32" r="7"/><circle cx="195" cy="32" r="7"/><circle cx="228" cy="70" r="7"/></g></svg><div class="login-copy"><h2>AI 辅助故障诊断<br>与事件协作</h2><p>从告警到复盘，核对只读证据，人工确认恢复。</p></div></section><section class="login-pane"><form id="login">' +
    mode() +
    "<h1>登录运维控制台</h1>" +
    (demo
      ? '<p class="muted">演示账号 admin 或 operator，密码 demo。</p>'
      : "") +
    '<label>账号<input name="username" autocomplete="username" required autofocus></label><label>密码<input type="password" name="password" autocomplete="current-password" required></label><label>验证码或恢复码<input name="code" autocomplete="one-time-code" placeholder="已启用二次验证时填写"></label><p class="error" role="alert"></p><button class="primary">登录</button></form></section></div>';
  root.querySelector("form").onsubmit = async (e) => {
    e.preventDefault();
    const f = e.currentTarget,
      b = f.querySelector("button");
    b.disabled = true;
    try {
      me = await request("/login", Object.fromEntries(new FormData(f)));
      session++;
      await render();
    } catch (err) {
      f.querySelector(".error").textContent = err.message;
    } finally {
      b.disabled = false;
    }
  };
}
function shell(page) {
  root.innerHTML =
    '<div class="shell"><aside>' +
    brand +
    '<button class="menu" aria-controls="main-nav" aria-expanded="false">菜单</button><nav id="main-nav" aria-label="主导航">' +
    Object.entries(pages)
      .filter(([key]) => (!["budget", "recovery"].includes(key) || me.role === "ADMIN") &&
        (!demo || !["teams", "collaboration"].includes(key)) && (!me.enrollmentRequired || key === "account"))
      .map(
        ([key, title]) =>
          '<a href="#' +
          key +
          '" ' +
          (page === key ? 'aria-current="page" ' : "") +
          'class="' +
          (page === key ? "active" : "") +
          '">' +
          icon(key) +
          title +
          "</a>",
      )
      .join("") +
    '</nav><div class="identity"><strong>' +
    esc(me.username) +
    '</strong><span class="small">' +
    esc(label(me.role)) +
    '</span><button data-op="logout">退出登录</button></div></aside><div><div class="bar"><span>工作空间　/　' +
    esc(pages[page] || "页面") +
    "</span>" +
    mode() +
    '</div><main><div class="progress">正在加载…</div></main></div></div>';
}
let poll;
function scheduleUpdates(page, id, params, version) {
  clearTimeout(poll);
  if (
    page !== "tasks" ||
    !(id ? [task] : data.page.items).some((t) =>
      ["PENDING", "RUNNING"].includes(t.status),
    )
  )
    return;
  poll = setTimeout(async () => {
    if (epoch !== version) return;
    if (document.hidden || dialog.open) {
      scheduleUpdates(page, id, params, version);
      return;
    }
    try {
      const fresh = id
        ? await request("/tasks/" + encodeURIComponent(id))
        : await request("/tasks/page?" + params);
      if (epoch !== version) return;
      if (id) {
        task = fresh;
        data.task = fresh;
        document.querySelector("main").innerHTML = taskDetail(task, data);
      } else {
        data.page = fresh;
        document.querySelector("#task-list").innerHTML = taskRows(data);
      }
      scheduleUpdates(page, id, params, version);
    } catch (err) {
      if (epoch === version) {
        const message = document.createElement("p");
        message.className = "retry";
        message.setAttribute("role", "alert");
        message.textContent = "自动刷新暂停：" + err.message + "。请手动刷新。";
        document.querySelector("main").prepend(message);
      }
    }
  }, 5000);
}
async function render() {
  clearTimeout(poll);
  const version = ++epoch,
    started = session,
    hash = location.hash;
  const isCurrentRender = () => epoch === version && session === started && location.hash === hash;
  let isCurrentView = isCurrentRender;
  if (dialog.open) dialog.close();
  if (!me) {
    login();
    return;
  }
  const [path, query = ""] = hash.slice(1).split("?"),
    [raw, id] = path.split("/"),
    page = me.enrollmentRequired ? "account" : raw || "overview",
    params = new URLSearchParams(query);
  shell(page);
  const menu = root.querySelector(".menu");
  const sidebar = root.querySelector("aside");
  menu.onclick = () => menu.setAttribute("aria-expanded", menu.getAttribute("aria-expanded") !== "true");
  sidebar.onkeydown = event => {
    if (event.key === "Escape" && menu.getAttribute("aria-expanded") === "true") {
      menu.setAttribute("aria-expanded", "false");
      menu.focus();
    }
  };
  sidebar.querySelector("nav").onclick = event => {
    if (event.target.closest("a")) menu.setAttribute("aria-expanded", "false");
  };
  const main = root.querySelector("main");
  try {
    if (!demo && !me.enrollmentRequired) {
      const currentTeams = await request("/teams");
      if (!isCurrentRender()) return;
      teams = currentTeams;
      if (activeTeam && !teams.some(t => t.id === activeTeam)) activeTeam = null;
      if (!id && teams.length > 1 && ["overview", "tickets", "tasks", "services", "alerts", "users", "improvements"].includes(page)) {
        const bar = root.querySelector(".bar");
        bar.insertAdjacentHTML("beforeend", select("teamScope", "当前团队",
          [["", "全部可见团队"], ...teams.map(t => [t.id, t.name])], activeTeam ?? "").replace("<select required", "<select"));
        bar.querySelector("[name=teamScope]").onchange = (e) => {
          activeTeam = Number(e.target.value) || null;
          if (query) location.hash = raw;
          else void render();
        };
      }
      if (["alerts", "tickets", "tasks", "improvements"].includes(page)) {
        params.delete("teamId");
        if (!id && activeTeam) params.set("teamId", activeTeam);
      }
    }
    const viewActor = me, selectedTeam = activeTeam;
    isCurrentView = () => isCurrentRender() && sameViewActor(me, viewActor) && activeTeam === selectedTeam;
    const fresh = await loadView(page, id, params, { me: viewActor, teams, activeTeam: selectedTeam, demo, request, isCurrent: isCurrentView });
    if (!isCurrentView()) return;
    data = fresh;
    ticket = data.ticket;
    task = data.task;
    const views = {
      notifications: notificationsPage,
      budget: budgetPage,
      recovery: recoveryPage,
      improvements: improvementsPage,
      account: () => accountPage(me),
      overview,
      services: servicesPage,
      alerts: alertsPage,
      tickets: ticketsPage,
      tasks: tasksPage,
      users: usersPage,
      teams: teamsPage,
      collaboration: collaborationPage,
    };
    main.innerHTML = data.shared ? collaborationPage(data) : ticket
      ? detail(ticket, data)
      : task
        ? taskDetail(task, data)
        : data.service
          ? observations(data.service, data.metrics, data.logs)
          : views[page](data);
    if (ticket && params.has("improvementId")) {
      const item = document.getElementById("improvement-" + params.get("improvementId"));
      if (item) item.focus();
    }
    for (const segment of main.querySelectorAll(".track [data-count]"))
      segment.style.flexGrow = segment.dataset.count;
    const compare = main.querySelector("form[data-compare]");
    if (compare) {
      const { before, after } = compare.elements;
      const validate = () => after.setCustomValidity(before.value === after.value ? "请选择不同的调查" : "");
      compare.onchange = validate;
      const older = compare.querySelector('button[type="button"]');
      let nextPage = 2;
      if (older) older.onclick = async () => {
        older.disabled = true;
        const message = compare.querySelector('[role="status"]');
        message.textContent = "";
        try {
          const result = await request("/tasks/page?ticketId=" + ticket.id + "&size=20&page=" + nextPage);
          if (!isCurrentView()) return;
          const known = new Set(Array.from(before.options, o => o.value));
          for (const item of result.items) {
            if (item.status !== "SUCCEEDED" || known.has(String(item.id))) continue;
            for (const field of [before, after]) field.add(new Option("调查 #" + item.id, item.id));
          }
          if (known.size < 2 && before.length > 1) before.selectedIndex = 1;
          validate();
          compare.querySelector('[type="submit"]').disabled = before.length < 2;
          if (nextPage * result.size >= result.total) older.remove();
          nextPage++;
          if (before.length === known.size) message.textContent = "本页没有更早的成功调查";
        } catch (e) {
          message.textContent = e.message;
        } finally {
          older.disabled = false;
        }
      };
      compare.onsubmit = e => {
        e.preventDefault();
        location.hash = "tasks/" + before.value + "?after=" + after.value;
      };
    }
    const filters = main.querySelector("form[data-filter]");
    if (filters)
      filters.onsubmit = (e) => {
        e.preventDefault();
        const query = new URLSearchParams();
        for (const [key, value] of new FormData(filters))
          if (value.trim()) query.set(key, value.trim());
        if (page === "tasks" && params.has("ticketId"))
          query.set("ticketId", params.get("ticketId"));
        if (["tickets", "tasks"].includes(page) && params.has("scope"))
          query.set("scope", params.get("scope"));
        location.hash = page + (query.size ? "?" + query : "");
      };
    scheduleUpdates(page, id, params, version);
  } catch (err) {
    if (!isCurrentView()) return;
    main.innerHTML =
      '<div class="retry"><p class="error" role="alert">' +
      esc(err.message) +
      '</p><button data-op="refresh">重新加载</button></div>';
  }
}
const inputLimits = { title: 200, source: 100, externalId: 200, name: 100, description: 500, resource: 200, username: 64, slug: 64 };
const input = (key, name, type = "text", value = "") =>
  "<label>" +
  name +
  '<input required name="' +
  key +
  '" type="' +
  type +
  '"' + (type === "datetime-local" ? ' step="0.001"' : "") + ' value="' +
  esc(value) +
  '" maxlength="' + (inputLimits[key] ?? 250) + '"></label>';
const area = (key, name, maxLength = 2000) =>
  "<label>" +
  name +
  '<textarea required name="' +
  key +
  '" maxlength="' + maxLength + '"></textarea></label>';
const select = (key, name, options, chosen) =>
  "<label>" +
  name +
  '<select required name="' +
  key + '" aria-label="' + esc(name) +
  '">' +
  options
    .map(
      ([v, n]) =>
        '<option value="' +
        esc(v) +
        '" ' +
        (v === chosen ? "selected" : "") +
        ">" +
        esc(n) +
        "</option>",
    )
    .join("") +
  "</select></label>";
function reportLate(message) {
  const host = dialog.open ? dialog : document.body;
  const notice = document.createElement("div");
  notice.className = "write-notice";
  notice.setAttribute("role", "status");
  notice.textContent = message + " ";
  const dismiss = document.createElement("button");
  dismiss.type = "button";
  dismiss.textContent = "知道了";
  dismiss.onclick = () => notice.remove();
  notice.append(dismiss);
  host.append(notice);
}
function form(title, fields, send, review) {
  const pageEpoch = epoch,
    owner = me;
  dialog.innerHTML =
    "<form><h2>" +
    title +
    "</h2>" +
    fields +
    '<p class="error" role="alert"></p><div class="actions"><button type="button" data-cancel>取消</button><button class="primary">确认</button></div></form>';
  for (const field of dialog.querySelectorAll("textarea[maxlength]")) {
    const remaining = document.createElement("small");
    remaining.className = "muted";
    field.closest("label").after(remaining);
    field.oninput = () => remaining.textContent = "还可输入 " + (field.maxLength - field.value.length) + " 字";
    field.oninput();
  }
  dialog.showModal();
  dialog.querySelector("[data-cancel]").onclick = () => dialog.close();
  dialog.querySelector("form").onsubmit = async (e) => {
    e.preventDefault();
    const f = e.currentTarget,
      btn = f.querySelector(".primary");
    const current = () =>
      pageEpoch === epoch && dialog.open && dialog.contains(f);
    btn.disabled = true;
    try {
      const next = await send(Object.fromEntries(new FormData(f)));
      if (!current()) {
        if (owner === me)
          reportLate(
            title +
              "已提交" +
              (typeof next === "string" ? "（" + next + "）" : "") +
              "。可刷新原页面核对。",
          );
        return;
      }
      dialog.close();
      if (typeof next === "string" && location.hash !== "#" + next)
        location.hash = next;
      else await render();
    } catch (err) {
      if (!current()) {
        if (owner === me)
          reportLate(
            title +
              (err.status ? "未提交：" : "提交结果未确认，请刷新核对：") +
              err.message,
          );
        return;
      }
      f.querySelector(".error").textContent = err.message;
      if (err.status === 409 && review) {
        try {
          const message = await review(f);
          if (current()) {
            f.querySelector(".error").textContent = message;
            btn.textContent = "重新确认";
          }
        } catch (readError) {
          if (current())
            f.querySelector(".error").textContent =
              "读取最新记录失败，请关闭后刷新核对。" + readError.message;
          btn.dataset.blocked = "1";
        }
      }
    } finally {
      btn.disabled = btn.dataset.blocked === "1";
    }
  };
}
root.onclick = async (e) => {
  const btn = e.target.closest("[data-op]");
  if (!btn) return;
  const [op, arg] = btn.dataset.op.split(":");
  const started = session;
  if (await accountAction(op, { form, input, request, render, me, sameSession: () => started === session, refreshMe: async (logout = false) => {
    if (started !== session) return;
    if (logout) return endSession();
    const fresh = await request("/me");
    if (started === session) me = fresh;
  } })) return;
  if (demo && ["serviceEdit", "maintenance", "maintenanceEnd", "userStatus", "userPassword", "retention"].includes(op)) {
    reportLate("模拟数据仅供体验故障处理流程。请在业务工作区管理服务配置、账号或历史记录。");
    return;
  }
  const actionEpoch = epoch;
  if (op === "export") {
    const id = ticket.id;
    btn.disabled = true;
    try {
      const blob = await exportTicket(id);
      if (started !== session) return;
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "ticket-" + id + ".md";
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      if (started === session) {
        if (err.status === 401) endSession();
        else reportLate(err.message);
      }
    } finally {
      btn.disabled = false;
    }
    return;
  }
  try {
    if (await teamAction(op, arg, { form, input, select, area, request, data, ticket, isCurrent: () => epoch === actionEpoch }))
      return;
    if (await productAction(op, arg, { form, input, request, data, ticket, me, render,
      isCurrent: () => epoch === actionEpoch
    })) return;
  } catch (err) {
    if (epoch === actionEpoch) reportLate(err.message);
    return;
  }
  if (op === "refresh") {
    await render();
    return;
  }
  if (op === "logout") {
    try {
      await request("/logout", {});
      if (started === session) endSession();
    } catch (err) {
      if (started === session) form("退出失败", "<p>" + esc(err.message) + "</p>", async () => {});
    }
    return;
  }
  const serviceSelect = (chosen) =>
    select(
      "serviceId",
      "关联服务",
      data.services.filter(s => s.active !== false).map((s) => [s.id, s.name + (data.teamNames?.size > 1 ? " · " + data.teamNames.get(s.teamId) : "")]),
      chosen,
    );
  if (op === "newTicket" || op === "fromAlert") {
    if (!data.services) {
      const opening = epoch;
      try {
        const services = await request(activeTeam ? "/services?teamId=" + activeTeam : "/services");
        if (opening !== epoch || dialog.open) return;
        data.services = services;
      } catch (err) {
        if (opening === epoch) reportLate("读取服务失败：" + err.message);
        return;
      }
    }
    if (!data.services.some(s => s.active !== false)) {
      reportLate("当前范围没有可用服务，请先在服务与资源中登记或启用服务。");
      return;
    }
    const a =
        op === "fromAlert"
          ? data.alerts.find((a) => String(a.id) === arg)
          : null,
      requestId = crypto.randomUUID();
    if (a && data.services.find(s => s.id === a.serviceId)?.active === false) {
      reportLate("关联服务已停用，无法从此告警创建工单。");
      return;
    }
    form(
      "创建工单",
      (a
        ? "<p>告警 #" +
          a.id +
          " · " +
          (a.teamId ? esc(data.teamNames.get(a.teamId)) + " / " : "") +
          esc(data.services.find((s) => s.id === a.serviceId)?.name) +
          "</p>"
        : serviceSelect()) + input("title", "事件标题", "text", a?.title),
      async (f) => {
        const t = await request("/tickets", {
          ...f,
          serviceId: a?.serviceId || Number(f.serviceId),
          ...(a ? { alertId: a.id } : {}),
          requestId,
        });
        return "tickets/" + t.id;
      },
    );
  }
  if (op === "action") {
    let reviewed = ticket;
    const fields =
      arg === "ASSIGN" || arg === "REASSIGN"
        ? select(
            "assigneeId",
            "处理人",
            data.users.filter(u => u.active !== false && (arg !== "REASSIGN" || u.id !== reviewed.assigneeId))
              .map((u) => [u.id, u.username]),
          )
        : "";
    const verification = arg === "VERIFY" ? select("verification", "恢复检测结果", [
      ["UNKNOWN", "未知，仍需核查"], ["PASSED", "通过，已有恢复依据"], ["FAILED", "失败，继续处理"]
    ]) : "";
    const reviewFields = arg === "CLOSE" ? area("impact", "影响范围") +
      input("startedAt", "故障开始时间", "datetime-local") + input("endedAt", "恢复时间", "datetime-local") +
      area("cause", "原因或尚未确定的原因") + area("uncertainty", "不确定性与证据缺口") : "";
    form(
      label(arg),
      fields + verification + reviewFields +
        area(
          "note",
          { VERIFY: "恢复验证依据", CLOSE: "复盘记录", REASSIGN: "交接说明" }[arg] || "处理说明",
          arg === "REASSIGN" ? 1800 : 2000,
        ),
      async (f) => {
        const { impact, startedAt, endedAt, cause, uncertainty, ...values } = f;
        await request("/tickets/" + reviewed.id + "/actions", {
          ...values,
          ...(impact ? { postmortem: { impact, startedAt: new Date(startedAt).toISOString(), endedAt: new Date(endedAt).toISOString(), cause, uncertainty } } : {}),
          ...(f.assigneeId ? { assigneeId: Number(f.assigneeId) } : {}),
          version: reviewed.version,
          action: arg,
        });
      },
      async () => {
        reviewed = await request("/tickets/" + reviewed.id);
        const latest = reviewed.timeline.at(-1);
        const owner =
          data.users?.find((u) => u.id === reviewed.assigneeId)?.username ||
          "待分派";
        return (
          "工单已更新，请复核后重新确认。当前" +
          label(reviewed.status) +
          "，负责人 " +
          owner +
          "，版本 " +
          reviewed.version +
          (latest ? "。最新记录：" + latest.actor + " · " + latest.note : "")
        );
      },
    );
  }
  if (op === "newService") {
    const choices = teams.filter(t => data.admin || t.teamRole === "MANAGER").map(t => [t.id, t.name]);
    form(
      "添加服务",
      input("name", "服务标识") +
        input("description", "服务说明") +
        input("resource", "关联资源") + (choices.length ? select("teamId", "归属团队", choices, activeTeam) : ""),
      async (f) => {
        await request("/services", { ...f, ...(f.teamId ? { teamId: Number(f.teamId) } : {}) });
      },
    );
  }
  if (op === "newUser")
    form(
      "添加用户",
      input("username", "账号") +
        input("password", "初始密码", "password") +
        select("role", "角色", [
          ["OPERATOR", "运维人员"],
          ["ADMIN", "管理员"],
        ]) + (teams.length > 1 ? select("teamId", "归属团队", teams.map(t => [t.id, t.name]), activeTeam) : ""),
      async (f) => {
        await request("/users", { ...f, ...(f.teamId ? { teamId: Number(f.teamId) } : {}) });
      },
    );
  if (op === "newAlert")
    form(
      "录入告警",
      serviceSelect() +
        input("title", "告警标题") +
        input("source", "来源") +
        input("externalId", "源端事件编号") +
        select("severity", "严重级别", [
          ["WARNING", "警告"],
          ["CRITICAL", "严重"],
          ["INFO", "提示"],
        ]) +
        input("occurredAt", "发生时间", "datetime-local"),
      async (f) => {
        await request("/alerts", {
          ...f,
          serviceId: Number(f.serviceId),
          occurredAt: new Date(f.occurredAt).toISOString(),
        });
      },
    );
  if (op === "investigate") {
    const currentTicket = ticket;
    let preview;
    try {
      preview = await request("/tasks/preview?ticketId=" + currentTicket.id);
    } catch (err) {
      if (epoch === actionEpoch) reportLate(err.message);
      return;
    }
    if (epoch !== actionEpoch) return;
    const localTime = (instant) => {
      const date = new Date(instant);
      return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 23);
    };
    const requestId = crypto.randomUUID();
    form(
      "发起只读调查",
      "<p>" + (currentTicket.teamId ? "团队 " + esc(data.teamNames.get(currentTicket.teamId)) + " · " : "") +
        "服务 " + esc(preview.service) + " · 环境 " + esc(preview.environment) +
        (preview.sourceId ? " · 数据源 " + esc(preview.sourceId) : "") +
        " · " + esc(label(preview.mode)) + "</p>" +
        (preview.recentSnapshot
          ? "<p>本次读取近期快照，范围由样例服务当前保留的请求决定。</p>"
          : input("windowStart", "查询开始（本地时间）", "datetime-local", localTime(preview.windowStart)) +
            input("windowEnd", "查询结束（本地时间）", "datetime-local", localTime(preview.windowEnd)) +
            "<p>最长一小时。尚未发生的时段会在结果中注明。</p>") +
        (preview.mode === "holmes" ? "<p>有可用证据时，HolmesGPT 会向已配置的模型供应商发送服务、环境、来源标识、时间窗口、指标和脱敏事件。请确认这些数据获准外发。调用可能产生 API 费用。</p>" : ""),
      async (fields) => {
        const payload = { ticketId: currentTicket.id, requestId, serviceVersion: preview.serviceVersion };
        if (!preview.recentSnapshot) {
          const start = new Date(fields.windowStart), end = new Date(fields.windowEnd);
          if (!(end > start) || end - start > 3600000) throw Error("请填写有效的起止时间，范围最长一小时。");
          payload.windowStart = start.toISOString();
          payload.windowEnd = end.toISOString();
        }
        const t = await request("/tasks", payload);
        return "tasks/" + t.id;
      },
    );
  }
  if (op === "feedback")
    form("填写人工反馈", area("feedback", "核查结果") + select("rating", "帮助程度", [
      ["HELPFUL", "有帮助"], ["PARTIAL", "部分正确"], ["UNHELPFUL", "无帮助"]
    ]), async (f) => {
      await request("/tasks/" + task.id + "/feedback", f);
    });
};
window.addEventListener("hashchange", render);
try {
  me = await request("/me");
  await render();
} catch (err) {
  if (err.status === 401) login();
  else {
    root.innerHTML =
      '<div class="retry"><p role="alert">' +
      esc(err.message) +
      "</p><button>重试</button></div>";
    root.querySelector("button").onclick = () => location.reload();
  }
}
