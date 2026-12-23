import assert from "node:assert/strict";
import test from "node:test";

const originalLocation = Object.getOwnPropertyDescriptor(globalThis, "location");
let accountAction, productAction;
try {
  Object.defineProperty(globalThis, "location", { configurable: true, value: { search: "" } });
  ({ accountAction } = await import("../public/account.js"));
  ({ productAction } = await import("../public/product.js"));
} finally {
  if (originalLocation) Object.defineProperty(globalThis, "location", originalLocation);
  else delete globalThis.location;
}

test("notification email remains owned by the account action", async () => {
  const calls = [];
  let submit;
  const handled = await accountAction("profile", {
    me: { email: "old@example.invalid" },
    input: (...args) => {
      calls.push(["input", ...args]);
      return "email-field";
    },
    form: (title, fields, callback) => {
      calls.push(["form", title, fields]);
      submit = callback;
    },
    request: async (...args) => calls.push(["request", ...args]),
    refreshMe: async () => calls.push(["refresh"]),
  });
  assert.equal(handled, true);
  assert.deepEqual(calls, [
    ["input", "email", "邮箱", "email", "old@example.invalid"],
    ["form", "通知邮箱", "email-field"],
  ]);
  assert.equal(await submit({ email: "new@example.invalid" }), "account");
  assert.deepEqual(calls.slice(2), [
    ["request", "/account/profile", { email: "new@example.invalid" }],
    ["refresh"],
  ]);
});

test("product actions do not duplicate the account profile handler", async () => {
  const unexpected = () => assert.fail("product action must not handle profile");
  assert.equal(await productAction("profile", "", {
    me: {}, form: unexpected, request: unexpected,
  }), false);
});
