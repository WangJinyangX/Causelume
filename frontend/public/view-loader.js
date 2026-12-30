// Route-specific view data, with the current session and team context supplied by the caller.
export function sameViewActor(current, expected) {
  // Profile refreshes can replace the object without changing the view scope.
  return current != null && current.id === expected.id && current.role === expected.role &&
    current.enrollmentRequired === expected.enrollmentRequired;
}

export async function loadView(page, id, params, { me, teams, activeTeam, demo, request: read, isCurrent }) {
  const ensureCurrent = () => {
    if (!isCurrent()) throw Error("View load cancelled");
  };
  // Do not begin dependent reads after the caller's view has changed. Already
  // dispatched reads may finish, but their results cannot advance this loader.
  const request = async path => {
    ensureCurrent();
    const result = await read(path);
    ensureCurrent();
    return result;
  };
  ensureCurrent();
  const state = { admin: me.role === "ADMIN", actorId: me.id, params, teams,
    managers: new Set(teams.filter(t => t.teamRole === "MANAGER").map(t => t.id)),
    teamNames: new Map(teams.map(t => [t.id, t.name])) };
  const scoped = (path, team = activeTeam) => team ? path + "?teamId=" + team : path;
  const query = params.size ? "?" + params : "";
  if (page === "account") return { ...state, me };
  if (page === "notifications") return { ...state, notifications: await request("/notifications" + query) };
  if (page === "budget") return { ...state, budget: await request("/budget" + query) };
  if (page === "recovery") return { ...state, recovery: await request("/recovery/status") };
  const list = async (name) =>
    request("/" + name + "/page?" + params.toString());
  switch (page) {
    case "overview":
      return { ...state, summary: await request(scoped("/overview")) };
    case "improvements":
      return { ...state, page: await list("improvements") };
    case "services": {
      const services = await request(id ? "/services" : scoped("/services"));
      if (!id) return { ...state, services };
      const service = services.find((s) => String(s.id) === id);
      if (!service) throw Error("服务不存在");
      const [metrics, logs] = await Promise.all(
        ["metrics", "logs"].map((key) =>
          request("/services/" + service.id + "/" + key),
        ),
      );
      return { ...state, service, metrics, logs };
    }
    case "alerts": {
      const [page, services] = await Promise.all([
        list("alerts"),
        request(scoped("/services")),
      ]);
      return { ...state, page, services, alerts: page.items };
    }
    case "tickets": {
      if (!id) {
        const [services, users, result] = await Promise.all([
          request(scoped("/services")), request(scoped("/users")), list("tickets"),
        ]);
        return { ...state, services, users, page: result };
      }
      const ticket = await request("/tickets/" + encodeURIComponent(id));
      if (ticket.collaboration) return { ...state, shared: ticket };
      const managesTicket = state.managers.has(ticket.teamId);
      const [services, users, invites, related] = await Promise.all([
        request(scoped("/services", ticket.teamId)), request(scoped("/users", ticket.teamId)),
        !demo && (state.admin || managesTicket || ticket.assigneeId === me.id) ?
          request("/tickets/" + encodeURIComponent(id) + "/invites") : null,
        request("/tasks/page?ticketId=" + encodeURIComponent(id) + "&size=20"),
      ]);
      if (params.has("timelinePage")) {
        const history = await request("/tickets/" + encodeURIComponent(id) + "/timeline?page=" + encodeURIComponent(params.get("timelinePage")) + "&size=50");
        ticket.timeline = [...history.items].reverse();
      }
      return {
        ...state,
        services,
        users,
        ticket,
        tasks: related.items,
        relatedTotal: related.total,
        demo,
        managesTicket,
        invites,
      };
    }
    case "tasks": {
      if (!id) {
        const [page, services] = await Promise.all([
          list("tasks"),
          request(scoped("/services")),
        ]);
        return { ...state, page, services };
      }
      if (params.has("after") && !demo) {
        const comparison = await request("/tasks/compare?" + new URLSearchParams({ before: id, after: params.get("after") }));
        return { ...state, comparison, task: comparison.before };
      }
      const task = await request("/tasks/" + encodeURIComponent(id));
      const ticket = await request("/tickets/" + task.ticketId);
      return { ...state, task, tickets: [ticket] };
    }
    case "users": {
      const [users, audit] = await Promise.all([
        request(scoped("/users")),
        !demo && state.admin ? request("/audit") : null,
      ]);
      return { ...state, users, audit };
    }
    case "teams": {
      const team = teams.find(t => String(t.id) === id);
      const members = team ? { team, items: await request("/teams/" + team.id + "/members") } : null;
      return { ...state, members };
    }
    case "collaboration":
      return id ? { ...state, shared: await request("/collaborations/" + encodeURIComponent(id)) } :
        { ...state, collaborations: await request("/collaborations" + query) };
    default:
      throw Error("页面不存在");
  }
}
