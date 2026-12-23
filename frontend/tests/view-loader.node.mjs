import assert from "node:assert/strict";
import test from "node:test";
import { loadView, sameViewActor } from "../public/view-loader.js";

function fixture(responses, overrides = {}) {
  const calls = [];
  const context = {
    me: { id: 17, role: "OPERATOR" },
    teams: [{ id: 3, name: "Demo", teamRole: "MANAGER" }],
    activeTeam: 3,
    demo: false,
    isCurrent: () => true,
    request: async (path) => {
      calls.push(path);
      assert.ok(Object.hasOwn(responses, path), `unexpected view request: ${path}`);
      const response = responses[path];
      if (response instanceof Error) throw response;
      return response;
    },
    ...overrides,
  };
  return { context, calls };
}

const params = (value = "") => new URLSearchParams(value);

test("overview uses the current team and produces page context", async () => {
  const summary = { openTickets: 2 };
  const { context, calls } = fixture({ "/overview?teamId=3": summary });
  const view = await loadView("overview", undefined, params(), context);
  assert.deepEqual(calls, ["/overview?teamId=3"]);
  assert.equal(view.summary, summary);
  assert.equal(view.actorId, 17);
  assert.equal(view.admin, false);
  assert.ok(view.managers.has(3));
  assert.equal(view.teamNames.get(3), "Demo");
});

test("ticket page loads the ticket team and related tasks", async () => {
  const ticket = { id: 7, teamId: 3, assigneeId: 17 };
  const { context, calls } = fixture({
    "/tickets/7": ticket,
    "/services?teamId=3": [],
    "/users?teamId=3": [],
    "/tickets/7/invites": [],
    "/tasks/page?ticketId=7&size=20": { items: [{ id: 8 }], total: 1 },
  });
  const view = await loadView("tickets", "7", params(), context);
  assert.equal(view.ticket, ticket);
  assert.deepEqual(view.tasks, [{ id: 8 }]);
  assert.equal(view.relatedTotal, 1);
  assert.equal(view.managesTicket, true);
  assert.deepEqual(calls, Object.keys({
    "/tickets/7": null,
    "/services?teamId=3": null,
    "/users?teamId=3": null,
    "/tickets/7/invites": null,
    "/tasks/page?ticketId=7&size=20": null,
  }));
});

test("shared ticket uses its collaboration view response", async () => {
  const shared = { id: 7, collaboration: true, notes: [], tasks: [] };
  const { context, calls } = fixture({ "/tickets/7": shared });
  const view = await loadView("tickets", "7", params(), context);
  assert.equal(view.shared, shared);
  assert.deepEqual(calls, ["/tickets/7"]);
});

test("ordinary request failure reaches the rendering caller", async () => {
  const failure = new Error("service unavailable");
  const { context } = fixture({ "/overview?teamId=3": failure });
  await assert.rejects(loadView("overview", undefined, params(), context), (error) => error === failure);
});

function pendingRead() {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return { promise, resolve };
}

test("an already obsolete view does not dispatch its first read", async () => {
  const { context, calls } = fixture({}, { isCurrent: () => false });
  await assert.rejects(loadView("overview", undefined, params(), context), /View load cancelled/);
  assert.deepEqual(calls, []);
});

test("view replacement while a detail read is pending stops dependent reads", async () => {
  let current = true;
  const first = pendingRead();
  const { context, calls } = fixture({ "/tasks/8": first.promise }, { isCurrent: () => current });
  const result = loadView("tasks", "8", params(), context);
  assert.deepEqual(calls, ["/tasks/8"]);
  current = false;
  first.resolve({ id: 8, ticketId: 7 });
  await assert.rejects(result, /View load cancelled/);
  assert.deepEqual(calls, ["/tasks/8"]);
});

test("view replacement during a parallel load does not advance to the next page read", async () => {
  let current = true;
  const related = pendingRead();
  const ticket = { id: 7, teamId: 3, assigneeId: 17 };
  const { context, calls } = fixture({
    "/tickets/7": ticket,
    "/services?teamId=3": [],
    "/users?teamId=3": [],
    "/tickets/7/invites": [],
    "/tasks/page?ticketId=7&size=20": related.promise,
  }, { isCurrent: () => current });
  const result = loadView("tickets", "7", params("timelinePage=2"), context);
  // Wait until the second batch has been dispatched, not for wall-clock time.
  await new Promise(setImmediate);
  assert.ok(calls.includes("/tasks/page?ticketId=7&size=20"));
  current = false;
  related.resolve({ items: [], total: 0 });
  await assert.rejects(result, /View load cancelled/);
  assert.ok(!calls.some(path => path.includes("/timeline?")));
});

test("a current ticket view still loads and orders the requested timeline", async () => {
  const ticket = { id: 7, teamId: 3, assigneeId: 17 };
  const { context, calls } = fixture({
    "/tickets/7": ticket,
    "/services?teamId=3": [],
    "/users?teamId=3": [],
    "/tickets/7/invites": [],
    "/tasks/page?ticketId=7&size=20": { items: [], total: 0 },
    "/tickets/7/timeline?page=2&size=50": { items: [{ id: 9 }, { id: 8 }] },
  });
  const view = await loadView("tickets", "7", params("timelinePage=2"), context);
  assert.deepEqual(view.ticket.timeline, [{ id: 8 }, { id: 9 }]);
  assert.equal(calls.at(-1), "/tickets/7/timeline?page=2&size=50");
});

test("a same-subject profile refresh does not abandon the current detail load", async () => {
  const initial = { id: 17, role: "OPERATOR", enrollmentRequired: false, email: "old@example.test" };
  let current = initial;
  const first = pendingRead();
  const { context, calls } = fixture({
    "/tasks/8": first.promise,
    "/tickets/7": { id: 7 },
  }, { me: initial, isCurrent: () => sameViewActor(current, initial) });
  const result = loadView("tasks", "8", params(), context);
  current = { ...initial, email: "new@example.test" };
  first.resolve({ id: 8, ticketId: 7 });
  const view = await result;
  assert.equal(view.actorId, 17);
  assert.deepEqual(view.tickets, [{ id: 7 }]);
  assert.deepEqual(calls, ["/tasks/8", "/tickets/7"]);
});

test("subject, role or required enrollment changes invalidate the view actor", () => {
  const initial = { id: 17, role: "OPERATOR", enrollmentRequired: false };
  assert.equal(sameViewActor({ ...initial }, initial), true);
  for (const current of [null, { ...initial, id: 18 }, { ...initial, role: "ADMIN" }, { ...initial, enrollmentRequired: true }]) {
    assert.equal(sameViewActor(current, initial), false);
  }
});
