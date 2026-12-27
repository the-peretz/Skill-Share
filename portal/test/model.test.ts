import test from "node:test";
import assert from "node:assert/strict";
import {
  replaceCommunityFile,
  filterSkills,
  buildPackage,
  api,
  type Skill,
  canReview,
  type User,
} from "../src/model.ts";

const skills = [
  {
    name: "Meeting Notes",
    slug: "meeting",
    description: "Summarize",
    team_id: "t",
    latest: { status: "pending" },
    released: null,
  },
  {
    name: "Help",
    slug: "help",
    description: "Notes",
    team_id: null,
    latest: { status: "released" },
    released: {},
  },
] as Skill[];
test("search includes descriptions, combines scope with status", () => {
  assert.deepEqual(filterSkills(skills, " NOTES ", "t", "pending"), [
    skills[0],
  ]);
  assert.deepEqual(filterSkills(skills, "notes", "", "released"), [skills[1]]);
  assert.deepEqual(filterSkills(skills, "meeting", "global", ""), []);
});
test("build package without losing files or comma-containing assertions", () => {
  const files = [{ path: "SKILL.md", content: "test" }],
    cases = [{ input: "go", expected: "hello, world\n\n next " }];
  assert.deepEqual(buildPackage(files, cases), {
    files: { "SKILL.md": "test" },
    cases: [{ input: "go", contains: ["hello, world", "next"] }],
  });
  assert.throws(() => buildPackage([...files, ...files], cases), /duplicate/i);
  assert.throws(
    () => buildPackage(files, [{ input: "go", expected: "  " }]),
    /expected/i,
  );
});
test("same-origin bearer and 401 session invalidation", async (t) => {
  let expired = false;
  t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    assert.equal(url, "/api/skills");
    assert.equal(
      new Headers(init.headers).get("Authorization"),
      "Bearer sample",
    );
    return Response.json({ detail: "Expired" }, { status: 401 });
  });
  await assert.rejects(
    api("sample", () => (expired = true))("/skills"),
    /Expired/,
  );
  assert.equal(expired, true);
});

test("a release remains discoverable during review of the next version", () => {
  const update = { ...skills[0], released: skills[1].released };
  assert.equal(filterSkills([update], "", "", "released").length, 1);
  assert.equal(filterSkills([update], "", "", "pending").length, 1);
});
test("validation messages omit the original credential payload", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    Response.json(
      {
        detail: [
          { loc: ["body", "password"], input: "sensitive", msg: "Too short" },
        ],
      },
      { status: 422 },
    ),
  );
  await assert.rejects(api()("/setup", { password: "sensitive" }), {
    message: "password · Too short",
  });
});
test("release download preserves the archive bytes", async (t) => {
  const bytes = new Uint8Array([80, 75, 3, 4, 255]);
  t.mock.method(
    globalThis,
    "fetch",
    async () =>
      new Response(bytes, {
        headers: {
          "Content-Type": "application/zip",
          "Content-Disposition": 'attachment; filename="example-1.0.0.zip"',
        },
      }),
  );
  const zip = await api("sample")<Blob>(
    "/skills/example/download",
    undefined,
    "GET",
    "example-1.0.0.zip",
  );
  assert.deepEqual(new Uint8Array(await zip.arrayBuffer()), bytes);
});
test("rejects a changed release before saving its archive", async (t) => {
  t.mock.method(
    globalThis,
    "fetch",
    async () =>
      new Response("new archive", {
        headers: {
          "Content-Type": "application/zip",
          "Content-Disposition": 'attachment; filename="example-2.0.0.zip"',
        },
      }),
  );
  await assert.rejects(
    api("sample")<Blob>(
      "/skills/example/download",
      undefined,
      "GET",
      "example-1.0.0.zip",
    ),
    /Refresh/,
  );
});
test("failed community replacements clear stale content and require another valid selection", async () => {
  for (const invalid of [new Uint8Array(262145), new Uint8Array([255])]) {
    const picker = { files: [new File([invalid], "bad.md")], value: "bad.md" };
    let content: string | null = "old instructions";
    const update = (text: string | null) => {
      content = text;
    };
    await assert.rejects(replaceCommunityFile(picker, update));
    assert.equal(content, null);
    assert.equal(picker.value, "");
    picker.files = [new File(["new instructions"], "good.md")];
    await replaceCommunityFile(picker, update);
    assert.equal(content, "new instructions");
  }
});

test("review requires a managed scope and every membership", () => {
  const user: User = {
    id: "owner",
    name: "Owner",
    email: "owner@example.org",
    active: true,
    is_admin: false,
    team_ids: ["t", "other"],
    department_ids: ["d", "second"],
    managed_department_ids: [],
    department_id: null,
    managed_team_ids: ["t"],
    managed_department_id: null,
  };
  const skill = { ...skills[0], department_id: "d", owner_id: user.id };
  assert.equal(canReview(user, skill), true);
  assert.equal(canReview(user, { ...skill, team_id: "other" }), false);
  assert.equal(
    canReview(user, { ...skill, department_id: "elsewhere" }),
    false,
  );
  const lead = { ...user, managed_team_ids: [], managed_department_ids: ["d"] };
  assert.equal(canReview(lead, skill), true);
  const second = { ...skill, department_id: "second" };
  assert.equal(canReview(user, second), true);
  assert.equal(canReview(lead, second), false);
  assert.equal(
    canReview({ ...lead, managed_department_ids: ["d", "second"] }, second),
    true,
  );
  assert.equal(canReview(lead, { ...skill, team_id: "absent" }), false);
  const global = { ...skill, team_id: null, department_id: null };
  assert.equal(canReview(lead, global), false);
  assert.equal(canReview({ ...lead, is_admin: true }, global), true);
});

test("loads every selected file or rejects the entire folder", async () => {
  const { readFolder } = await import("../src/model.ts");
  function entry(path: string, body: string | Uint8Array = "ok") {
    const file = new File([body], path.split("/").pop()!);
    return Object.defineProperty(file, "webkitRelativePath", { value: path });
  }
  const main = entry("demo/SKILL.md");
  const nested = entry("demo/docs/readme.md");
  assert.deepEqual(await readFolder([nested, main]), [
    { path: "SKILL.md", content: "ok" },
    { path: "docs/readme.md", content: "ok" },
  ]);
  for (const files of [
    [],
    [nested],
    [main, entry("other/test")],
    [main, entry("demo/../secret")],
    [main, entry("demo/.env")],
    [main, entry("demo/skill.md")],
    [main, entry("demo/data", new Uint8Array([255]))],
    [main, entry("demo/data", "\0")],
    [main, ...Array(64).fill(nested)],
  ])
    await assert.rejects(readFolder(files));
});

test("compare changed content including empty files and prototype names", async () => {
  const { fileChanges } = await import("../src/model.ts");
  assert.deepEqual(
    fileChanges(
      { same: "keep", constructor: "", "SKILL.md": "one" },
      { same: "keep", added: "", "SKILL.md": "two" },
    ),
    [
      { path: "SKILL.md", before: "one", after: "two", status: "Modified" },
      { path: "added", before: undefined, after: "", status: "Added" },
      { path: "constructor", before: "", after: undefined, status: "Removed" },
    ],
  );
});
