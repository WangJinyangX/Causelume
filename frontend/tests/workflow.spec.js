import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
const heading = (page, name) =>
  page.getByRole("heading", { name, exact: true });
const button = (page, name) => page.getByRole("button", { name, exact: true });
const me = { id: 1, username: "admin", role: "ADMIN" };
const service = {
  id: 4,
  name: "checkout",
  resource: "HTTP",
  description: "结算",
};
const ticket = {
  id: 7,
  title: "结算故障",
  serviceId: 4,
  version: 0,
  status: "OPEN",
  createdAt: "2026-11-06T10:00:00Z",
  timeline: [],
};
const alert = { id: 11, title: "超时告警", serviceId: 4, severity: "WARNING" };
const blankWork = { total: 0, items: [] };
const overview = { workItems: { mine: blankWork, unassigned: blankWork, recovery: blankWork },
  activeCriticalAlerts: 0, latestTask: null };
const pending = { id: 5, ticketId: 7, status: "PENDING" };

test("冻结证据按前后窗对照，交换顺序后重读，撤权后清空", async ({ page }) => {
  const task = id => ({ id, ticketId: 7, status: "SUCCEEDED", result: {
    sourceId: "prom-loki", snapshotId: "snap-" + id, service: "orders", environment: "local",
    evidence: [{ source: "sample", detail: "HTTP " + (id === 5 ? 503 : 200) }],
    observations: { traces: { source: "skywalking", status: "ok", samples: [{
      kind: "SERVER", timestampNs: "1793505600100000001", event: id === 5 ? "span_error" : "span_ok", duration_ms: 40,
    }] } },
    possibleCause: "需核对依赖", uncertainty: "只有两次请求", recommendation: "复查服务日志",
  } });
  let revoked = false;
  await serve(page, (path, body, params) => {
    if (path === "/tasks/page") return { body: { items: [task(6), task(5), pending], total: 3 } };
    if (path === "/tasks/compare") {
      if (revoked) return { status: 404, body: { message: "记录不存在" } };
      const [before, after] = ["before", "after"].map(k => task(Number(params.get(k))));
      return { body: { before, after, comparable: before.id === 5, reasons: ["实际窗口重叠或顺序相反"],
        deltas: { min_up: 0, requests: 1, errors: -2, mean_seconds: -0.15 } } };
    }
  });
  await page.goto("/#tickets/7");
  await expect(page.getByLabel("前窗")).toHaveValue("5");
  await button(page, "对照冻结证据").click();
  await expect(page.locator(".comparison > div").first()).toContainText("HTTP 503");
  await expect(page.locator(".comparison > div").first()).toContainText("SERVER · span_error · 40 ms");
  await expect(page.locator(".comparison > div").last()).toContainText("HTTP 200");
  await expect(page.getByText("5xx 增量 -2")).toBeVisible();
  await page.getByRole("link", { name: /交换前后窗/ }).click();
  await expect(page.getByText("实际窗口重叠或顺序相反")).toBeVisible();
  await expect(page.getByText("5xx 增量 -2")).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  revoked = true;
  await page.reload();
  await expect(page.getByText(/记录不存在/)).toBeVisible();
  await expect(page.getByText("HTTP 503")).toHaveCount(0);
});

test("保留后窗选择并跨页选取更早的成功调查", async ({ page }) => {
  await serve(page, (path, body, params) => {
    if (path !== "/tasks/page") return;
    const older = params.get("page") === "2";
    const items = older ? [{ ...pending, id: 1, status: "SUCCEEDED" }] :
      Array.from({ length: 20 }, (_, i) => ({ ...pending, id: 21 - i, status: i ? "FAILED" : "SUCCEEDED" }));
    return { body: { items, size: 20, total: 21, page: older ? 2 : 1 } };
  });
  await page.goto("/#tickets/7");
  await expect(button(page, "对照冻结证据")).toBeDisabled();
  await button(page, "加载更早的成功调查").click();
  await expect(page.getByLabel("前窗")).toHaveValue("1");
  await expect(page.getByLabel("后窗")).toHaveValue("21");
  await expect(button(page, "对照冻结证据")).toBeEnabled();
  await expect(button(page, "加载更早的成功调查")).toBeHidden();
});

test("严格生产 CSP 下概览按真实队列数量显示比例", async ({ page }) => {
  const config = readFileSync(new URL("../../deploy/caddy/Caddyfile", import.meta.url), "utf8");
  const policy = config.match(/Content-Security-Policy "([^"]+)"/)[1];
  await page.addInitScript(() => {
    window.cspViolations = [];
    document.addEventListener("securitypolicyviolation", e => window.cspViolations.push(e.effectiveDirective));
  });
  await page.route("**/index.html", async route => {
    const response = await route.fetch();
    await route.fulfill({ response, headers: { ...response.headers(), "Content-Security-Policy": policy } });
  });
  await serve(page, path => path === "/overview" ? { body: {
    ...overview, openTickets: 0, criticalAlerts: 0, activeTasks: 4, services: 1, recentTickets: [], recentAlerts: [],
    taskCounts: { PENDING: 3, RUNNING: 1, FAILED: 0, SUCCEEDED: 0 }
  } } : undefined);
  await page.goto("/index.html#overview");
  const bars = page.locator(".track i");
  await expect(bars).toHaveCount(2);
  const [first, second] = await bars.evaluateAll(nodes => nodes.map(n => n.getBoundingClientRect().width));
  expect(first / second).toBeCloseTo(3, 1);
  expect(await page.evaluate(() => window.cspViolations)).toEqual([]);
});

test("投递异常翻页保持管理范围，核对预算可填写六位小数", async ({ page }) => {
  let amount;
  await serve(page, (path, body, params) => {
    if (path === "/notifications") return { body: { items: [{
      id: 9, recipientId: 8, eventType: "ALERT", ticketId: 7, mailStatus: "UNKNOWN", attempts: 1,
      message: params.has("afterId") && params.get("scope") === "delivery" ? "较早的异常" : "首条异常"
    }], nextCursor: params.has("afterId") ? null : 9 } };
    if (path === "/budget") return { body: { mode: "holmes", usageDateUtc: "2026-12-10", usageByModel: [{
      model: "gpt-6.2-sol", investigations: 2, called: 2, skipped: 0, unknownExecution: 0,
      inputTokens: 120, inputReported: 1, outputTokens: 20, outputReported: 1,
      estimatedUsd: 0.001, estimatedReported: 1, actualUsd: null, actualReported: 0
    }], reservations: [{ taskId: 5, state: "UNKNOWN", reservedUsd: 1 }] } };
    if (path === "/budget/5/reconcile") { amount = body.actualCostUsd; return { body: { ok: true } }; }
  });
  await page.goto("/#notifications?scope=delivery");
  await expect(button(page, "标记已读")).toHaveCount(0);
  await page.getByRole("link", { name: "更早通知" }).click();
  await expect(page.getByText("较早的异常")).toBeVisible();
  await page.getByRole("link", { name: "模型预算" }).click();
  await expect(page.getByText("2026-12-10 UTC 账本日")).toBeVisible();
  await expect(page.getByText("gpt-6.2-sol", { exact: true })).toBeVisible();
  await expect(page.getByText(/输入 token 120 \(1\/2 已记录\)/)).toBeVisible();
  await expect(page.getByText(/估算 \$0\.001 .*已核对 未知/)).toBeVisible();
  await button(page, "核对费用").click();
  await page.getByLabel("供应商实际费用（美元）").fill("0.123456");
  await page.getByLabel("核对依据").fill("模拟对账单");
  await button(page, "确认").click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(amount).toBe(0.123456);
});

test("服务与账号目录翻页，服务编辑冲突保留草稿并复核", async ({ page }) => {
  const writes = [];
  const current = { ...service, id: 105, name: "second-service", environment: "test", ownerId: 201, active: true, version: 1 };
  await serve(page, (path, body, params) => {
    if (path === "/services") return params.has("afterId")
      ? { body: [{ ...current, resource: writes.length ? "最新资源" : "原始资源", version: writes.length ? 2 : 1 }] }
      : { body: [service], headers: { "X-Next-Cursor": "4" } };
    if (path === "/users") return params.has("afterId")
      ? { body: [{ id: 201, username: "第二页运维", active: true }] }
      : { body: [me], headers: { "X-Next-Cursor": "1" } };
    if (path === "/sources") return { body: { sources: [] } };
    if (path === "/services/105") {
      writes.push(body);
      return writes.length === 1 ? { status: 409, body: { message: "版本冲突" } } : { body: current };
    }
  });
  await page.goto("/#services");
  await page.locator("article").filter({ hasText: "second-service" }).getByRole("button", { name: "编辑" }).click();
  await expect(page.getByLabel("默认负责人")).toHaveValue("201");
  await page.getByLabel("描述").fill("我的草稿");
  await button(page, "确认").click();
  await expect(page.getByRole("dialog").getByRole("alert")).toContainText("最新资源");
  await expect(page.getByLabel("描述")).toHaveValue("我的草稿");
  await expect(page.getByLabel("资源标识")).toHaveValue("最新资源");
  expect(writes).toHaveLength(1);
  await button(page, "重新确认").click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(writes[1]).toMatchObject({ version: 2, description: "我的草稿", resource: "最新资源" });
});

test("绑定期间会话失效清除密钥，登录时可补验证码", async ({ page }) => {
  let first = true;
  await serve(page, (path, body) => {
    if (path === "/me") return { body: { ...me, enrollmentRequired: true } };
    if (path === "/account/mfa/enroll") return { body: { secret: "ONLYFORFIRSTUSER" } };
    if (path === "/account/mfa/confirm") return { status: 401, body: { message: "请重新登录" } };
    if (path === "/login") {
      if (first) { first = false; return { status: 401, body: { message: "请输入验证码", code: "MFA_REQUIRED" } }; }
      return { body: { ...me, id: 12, username: body.username, mfaEnabled: true } };
    }
  });
  await page.goto("/#account");
  await button(page, "绑定验证器").click();
  await page.getByLabel("当前密码").fill("test-fixture");
  await button(page, "确认").click();
  await expect(page.locator("code")).toHaveText("ONLYFORFIRSTUSER");
  await button(page, "输入验证码完成绑定").click();
  await page.getByLabel("六位验证码").fill("123456");
  await button(page, "确认").click();
  await expect(heading(page, "登录运维控制台")).toBeVisible();
  await expect(page.locator("#dialog input")).toHaveCount(0);
  await page.getByLabel("账号", { exact: true }).fill("second");
  await page.getByLabel("密码", { exact: true }).fill("second-test-password");
  await button(page, "登录").click();
  await expect(page.getByRole("alert")).toHaveText("请输入验证码");
  await expect(page.getByLabel("密码", { exact: true })).toHaveValue("second-test-password");
  await page.getByLabel("验证码或恢复码").fill("654321");
  await button(page, "登录").click();
  await expect(heading(page, "账户安全")).toBeVisible();
  await expect(page.getByText("ONLYFORFIRSTUSER")).toHaveCount(0);
});

test("本队管理员可调优先级和重开工单，不能代负责人导出或新增改进", async ({ page }) => {
  let status = "PROCESSING";
  await serve(page, path => {
    if (path === "/me") return { body: { id: 12, username: "manager", role: "OPERATOR" } };
    if (path === "/teams") return { body: [{ id: 1, name: "默认团队", teamRole: "MANAGER" }] };
    if (path === "/tickets/7") return { body: { ...ticket, teamId: 1, assigneeId: 20, status } };
  });
  await page.goto("/#tickets/7");
  await page.getByText("更多操作", { exact: true }).click();
  await expect(button(page, "优先级")).toBeVisible();
  await expect(page.locator("[data-op=reopen]")).toHaveCount(0);
  status = "CLOSED";
  await page.reload();
  await page.getByText("更多操作", { exact: true }).click();
  await expect(button(page, "重新打开")).toBeVisible();
  await expect(page.locator("[data-op=priority], [data-op=export], [data-op=improvement]")).toHaveCount(0);
});

test("普通成员仅作为负责人时可导出和重开，关闭后禁止调整优先级", async ({ page }) => {
  let assigneeId = 20;
  await serve(page, path => {
    if (path === "/me") return { body: { id: 12, username: "oncall", role: "OPERATOR" } };
    if (path === "/tickets/7") return { body: { ...ticket, assigneeId, status: "CLOSED",
      improvements: [{ id: 80, title: "我负责的事项", ownerId: 12, status: "OPEN" }]
    } };
  });
  await page.goto("/#tickets/7");
  await expect(page.getByRole("heading", { name: new RegExp(ticket.title) })).toBeVisible();
  await expect(page.locator("[data-op=export]")).toHaveCount(0);
  await expect(page.locator("[data-op=reopen]")).toHaveCount(0);
  await expect(button(page, "标记完成")).toBeVisible();
  assigneeId = 12;
  await page.reload();
  await page.getByText("更多操作", { exact: true }).click();
  await expect(button(page, "导出复盘")).toBeVisible();
  await expect(button(page, "重新打开")).toBeVisible();
  await expect(page.locator("[data-op=priority]")).toHaveCount(0);
});
test("导出复盘以 JSON POST 下载服务端 Markdown", async ({ page }) => {
  await serve(page);
  const calls = [];
  let allowed = false;
  const downloads = [];
  page.on("download", download => downloads.push(download));
  const content = "# Causelume 工单 #7\n\n    cause = sampled failure\n";
  await page.route("**/api/tickets/7/export?format=markdown", async route => {
    const req = route.request();
    calls.push({ method: req.method(), type: req.headers()["content-type"], body: req.postDataJSON() });
    if (!allowed) {
      await route.fulfill({ status: 403, contentType: "application/json", body: JSON.stringify({ message: "需要工单负责人权限" }) });
      return;
    }
    await route.fulfill({ status: 200, contentType: "text/markdown;charset=UTF-8", body: content });
  });
  await page.goto("/#tickets/7");
  await page.getByText("更多操作", { exact: true }).click();
  await button(page, "导出复盘").click();
  await expect(page.getByRole("status")).toContainText("需要工单负责人权限");
  expect(downloads).toHaveLength(0);
  allowed = true;
  const downloaded = page.waitForEvent("download");
  await button(page, "导出复盘").click();
  const download = await downloaded;
  expect(download.suggestedFilename()).toBe("ticket-7.md");
  expect(readFileSync(await download.path(), "utf8")).toBe(content);
  expect(calls).toEqual(Array(2).fill({ method: "POST", type: "application/json", body: {} }));
});
async function serve(page, respond) {
  await page.route("**/api/**", async (route) => {
    const req = route.request(),
      url = new URL(req.url()),
      path = url.pathname.slice(4);
    const payload = req.method() === "POST" ? req.postDataJSON() : null;
    const overrides = await respond?.(path, payload, url.searchParams);
    const paged = (items) => ({
      items,
      total: items.length,
      page: 1,
      size: 20,
    });
    const tables = {
      "/me": me,
      "/teams": [{ id: 1, slug: "default", name: "默认团队" }],
      "/tickets": [ticket],
      "/tickets/7": ticket,
      "/tickets/7/invites": [],
      "/alerts": [alert],
      "/services": [service],
      "/users": [me],
      "/tasks": [pending],
      "/audit": [],
      "/overview": {
        ...overview, openTickets: 1,
        criticalAlerts: 0,
        activeTasks: 1,
        services: 1,
        taskCounts: { PENDING: 1, RUNNING: 0, SUCCEEDED: 0, FAILED: 0 },
        recentTickets: [ticket],
        recentAlerts: [alert],
      },
      "/tickets/page": paged([ticket]),
      "/alerts/page": paged([alert]),
      "/tasks/page": paged([pending]),
      "/tasks/5": pending,
    };
    const body = overrides?.body ?? tables[path];
    await route.fulfill({
      status: overrides?.status ?? (body === undefined ? 404 : 200),
      headers: overrides?.headers,
      json: body ?? { message: "missing " + path },
    });
  });
}
test("工单列表手动建单、告警关联建单，列表不拉取告警", async ({ page }) => {
  const writes = [];
  let alertReads = 0;
  await serve(page, (path, body) => {
    if (path.startsWith("/alerts")) alertReads++;
    if (path === "/tickets" && body) {
      writes.push(body);
      return { body: ticket };
    }
  });
  await page.goto("/#tickets");
  await page.getByRole("button", { name: "创建工单" }).click();
  await expect(page.getByLabel("事件标题")).toBeVisible();
  await page.getByLabel("事件标题").fill("手工创建");
  await button(page, "确认").click();
  await expect(page).toHaveURL(/#tickets\/7$/);
  expect(alertReads).toBe(0);
  expect(writes[0]).not.toHaveProperty("alertId");
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "告警中心" })
    .click();
  await button(page, "创建工单").click();
  await expect(page.getByLabel("事件标题")).toHaveValue("超时告警");
  await button(page, "确认").click();
  await expect(page).toHaveURL(/#tickets\/7$/);
  expect(writes[1].alertId).toBe(11);
});
for (const interrupt of ["取消", "离开页面"]) {
  test("提交后" + interrupt + "，迟到响应不打断新弹窗", async ({ page }) => {
    let start, done;
    const started = new Promise((r) => (start = r)),
      release = new Promise((r) => (done = r));
    await serve(page, async (path, body) => {
      if (path === "/tickets" && body) {
        start();
        await release;
        return { body: ticket };
      }
    });
    await page.goto("/#services");
    await heading(page, "服务与资源").waitFor();
    await page
      .getByRole("navigation")
      .getByRole("link", { name: "值班工作台" })
      .click();
    await page.getByRole("button", { name: "创建工单" }).click();
    await page.getByLabel("事件标题").fill("旧工单");
    await button(page, "确认").click();
    await started;
    if (interrupt === "取消") await button(page, "取消").click();
    else {
      await page.goBack();
      await heading(page, "服务与资源").waitFor();
    }
    if (interrupt === "取消")
      await page.getByRole("button", { name: "创建工单" }).click();
    else await page.getByRole("button", { name: "添加服务" }).click();
    done();
    await expect(page.getByRole("status")).toContainText("已提交");
    await expect(page.getByRole("dialog")).toBeVisible();
    await expect(page).toHaveURL(
      interrupt === "取消" ? /#overview$/ : /#services$/,
    );
  });
}
test("并发冲突显示最新工单内容，保留输入并重新确认", async ({ page }) => {
  let writes = [],
    conflict = false;
  await serve(page, (path, body) => {
    if (path === "/tickets/7/actions") {
      writes.push(body);
      if (!conflict) {
        conflict = true;
        return { status: 409, body: { message: "版本已变化" } };
      }
      return { body: ticket };
    }
    if (path === "/tickets/7" && conflict)
      return {
        body: {
          ...ticket,
          version: 1,
          status: "ASSIGNED",
          assigneeId: 1,
          timeline: [
            {
              actor: "admin",
              action: "ASSIGN",
              note: "另一位同事已派工",
              createdAt: ticket.createdAt,
            },
          ],
        },
      };
  });
  await page.goto("/#tickets/7");
  await button(page, "添加记录").click();
  await page.getByLabel("处理说明").fill("保留我的现场记录");
  await button(page, "确认").click();
  await expect(page.getByRole("dialog")).toContainText("另一位同事已派工");
  await expect(page.getByLabel("处理说明")).toHaveValue("保留我的现场记录");
  expect(writes).toHaveLength(1);
  await button(page, "重新确认").click();
  await expect(page.getByRole("dialog")).not.toBeVisible();
  expect(writes.map((w) => w.version)).toEqual([0, 1]);
  expect(writes[1].note).toBe("保留我的现场记录");
});
test("概览计入待执行调查", async ({ page }) => {
  await serve(page);
  await page.goto("/#overview");
  await expect(page.getByText(/等待调查\s*1 项/)).toBeVisible();
});
test("工单分页和筛选通过查询参数交给服务端", async ({ page }) => {
  const reads = [];
  await serve(page, (path, body, params) => {
    if (path !== "/tickets/page") return;
    reads.push(new URLSearchParams(params));
    const p = Number(params.get("page") || 1);
    const total = params.has("status") ? 1 : 23;
    return {
      body: {
        page: p,
        size: 20,
        total,
        items: [{ ...ticket, title: "服务端第 " + p + " 页" }],
      },
    };
  });
  await page.goto("/#tickets");
  await page.getByRole("link", { name: "下一页" }).click();
  await expect(page.getByText("服务端第 2 页")).toBeVisible();
  await page.getByLabel("工单状态").selectOption("ASSIGNED");
  await page.getByLabel("处理人").selectOption("1");
  await page.getByLabel("搜索工单").fill("结算");
  await button(page, "筛选").click();
  await expect(page.getByText("共 1 条")).toBeVisible();
  const last = reads.at(-1);
  expect([
    last.get("status"),
    last.get("assigneeId"),
    last.get("q"),
    last.get("page"),
  ]).toEqual(["ASSIGNED", "1", "结算", null]);
});
test("告警筛选级别和服务，空页可清除", async ({ page }) => {
  await serve(page, (path, body, params) => {
    if (
      path === "/alerts/page" &&
      params.get("severity") === "CRITICAL" &&
      params.get("serviceId") === "4"
    )
      return { body: { page: 1, size: 20, total: 0, items: [] } };
  });
  await page.goto("/#alerts");
  await page.getByLabel("严重级别").selectOption("CRITICAL");
  await page.getByLabel("关联服务").selectOption("4");
  await button(page, "筛选").click();
  await expect(page.getByText("暂无记录")).toBeVisible();
  await page.getByRole("link", { name: "清除筛选" }).click();
  await expect(page.getByText("超时告警")).toBeVisible();
});
test("任务列表使用摘要，详情自动刷新，离开页面后停止", async ({ page }) => {
  let detailReads = 0,
    listReads = 0;
  await page.clock.install();
  await serve(page, (path) => {
    if (path === "/tasks/page") {
      listReads++;
      return {
        body: {
          page: 1,
          size: 20,
          total: 1,
          items: [{ ...pending, summary: "待采集结算样本" }],
        },
      };
    }
    if (path === "/tasks/5") {
      detailReads++;
      return {
        body: { ...pending, status: detailReads === 1 ? "PENDING" : "RUNNING" },
      };
    }
  });
  await page.goto("/#tasks");
  await expect(page.getByText("待采集结算样本")).toBeVisible();
  expect(detailReads).toBe(0);
  await page.getByRole("link", { name: "#5" }).click();
  await expect(heading(page, "调查 #5")).toBeVisible();
  await expect(page.getByText("等待调查", { exact: true })).toBeVisible();
  await page.clock.fastForward(5100);
  await expect(page.getByText("调查中", { exact: true })).toBeVisible();
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "服务与资源" })
    .click();
  await heading(page, "服务与资源").waitFor();
  const last = detailReads;
  await page.clock.fastForward(16000);
  expect(detailReads).toBe(last);
  expect(listReads).toBe(1);
});

test("工作台按当前团队建单，两个同名服务不混用", async ({ page }) => {
  const teams = [{ id: 1, name: "Alpha" }, { id: 2, name: "Beta" }];
  const services = teams.map(t => ({ ...service, id: t.id, teamId: t.id }));
  let created;
  await serve(page, (path, body, params) => {
    if (path === "/teams") return { body: teams };
    if (path === "/services") return { body: services.filter(s =>
      !params.has("teamId") || s.teamId === Number(params.get("teamId"))) };
    if (path === "/tickets" && body) {
      created = body;
      return { body: ticket };
    }
    if (path === "/tickets/7") return { body: { ...ticket, teamId: 2, serviceId: 2 } };
  });
  await page.goto("/#overview");
  await page.getByLabel("当前团队").selectOption("2");
  await page.getByRole("button", { name: /创建工单/ }).click();
  await expect(page.locator("dialog option")).toHaveText(["checkout · Beta"]);
  await page.getByLabel("事件标题").fill("仅 Beta");
  await button(page, "确认").click();
  await expect(page).toHaveURL(/#tickets\/7$/);
  expect(created.serviceId).toBe(2);
  await expect(page.locator("main")).toContainText("Beta");
  await expect(page.getByLabel("当前团队")).toHaveCount(0);
  await page.goto("/#tickets");
  await page.getByLabel("当前团队").selectOption("");
  await expect(page.locator("main select[name=serviceId] option")).toHaveCount(3);
  await expect(page.locator("main select[name=serviceId]")).toContainText("Alpha");
  await expect(page.locator("main select[name=serviceId]")).toContainText("Beta");
});

test("待核对账本和协作邀请可继续浏览", async ({ page }) => {
  await serve(page, (path, body, params) => {
    if (path === "/budget") return { body: { mode: "holmes", nextCursor: 103,
      reservations: params.get("state") === "UNKNOWN" && params.get("afterId") === "103"
        ? [{ taskId: 2, state: "UNKNOWN", reservedUsd: 1 }] : [] } };
    if (path === "/collaborations") return { body: params.get("afterId") === "11"
      ? [{ id: 7, inviteId: 10, title: "上月工单", status: "OPEN" }]
      : Array.from({ length: 100 }, (_, i) => ({ ...ticket, id: i + 20, inviteId: 110 - i })) };
  });
  await page.goto("/#budget");
  await page.getByText("仅待核对").click();
  await expect(heading(page, "待核对记录")).toBeVisible();
  await page.getByText("更早记录").click();
  await expect(page.getByText("调查 #2")).toBeVisible();
  await page.goto("/#collaboration");
  await page.getByText("更早邀请").click();
  await expect(page.getByText(/上月工单/)).toBeVisible();
});

test("邀请协作者可以同时分享不同分页的调查", async ({ page }) => {
  let shared;
  await serve(page, (path, body, params) => {
    if (path === "/tickets/7") return { body: { ...ticket, status: "PROCESSING", assigneeId: 1 } };
    if (path === "/tasks/page" && params.get("status") === "SUCCEEDED") {
      const current = Number(params.get("page"));
      return { body: { total: 2, page: current, size: 1, items: [{ id: 3 - current, summary: "冻结证据" }] } };
    }
    if (path === "/tickets/7/invites" && body) {
      shared = body;
      return { body: { id: 5 } };
    }
  });
  await page.goto("/#tickets/7");
  await page.getByText("更多操作", { exact: true }).click();
  await button(page, "邀请跨团队协作").click();
  await page.getByLabel("协作账号").fill("peer");
  await page.getByLabel(/调查 #2/).check();
  await button(page, "更早调查").click();
  await page.getByLabel(/调查 #1/).check();
  await button(page, "确认").click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(shared).toEqual({ username: "peer", taskIds: [2, 1] });
});
