export interface Group {
  id: string;
  name: string;
}
export interface User extends Group {
  email: string;
  is_admin: boolean;
  active: boolean;
  managed_by?: "local" | "combined" | "scim" | "oidc";
  suspended?: boolean;
  granted?: boolean;
  team_ids: string[];
  managed_team_ids: string[];
  managed_department_ids: string[];
  department_ids: string[];
  managed_department_id: string | null;
  department_id: string | null;
}
export interface Session {
  token: string;
  user: User;
}
export interface Version {
  id: string;
  version: string;
  status: string;
  scan: string;
  evaluation: string;
  decision: string;
  approval_blocked: string | null;
  reason: string;
  case_results: boolean[];
  created_at: string;
}
export interface Inspection extends Version {
  source?: { repo: string; path: string; digest: string };
  name: string;
  description: string;
  changelog: string | null;
  feedback?: string;
  files: Record<string, string>;
  cases: { input: string; contains: string[] }[];
}
export interface Skill {
  slug: string;
  name: string;
  description: string;
  owner_id: string;
  team_id: string | null;
  department_id: string | null;
  latest: Version;
  released: Version | null;
  install_count?: number;
}
export function role(user: User) {
  if (user.is_admin) return "Administrator";
  return user.managed_team_ids.length || user.managed_department_ids.length
    ? "Manager"
    : "Member";
}

export function canReview(user: User, skill: Skill) {
  const { team_id, department_id } = skill;
  return (
    user.is_admin ||
    ((!team_id || user.team_ids.includes(team_id)) &&
      (!department_id || user.department_ids.includes(department_id)) &&
      ((team_id !== null && user.managed_team_ids.includes(team_id)) ||
        (department_id !== null &&
          user.managed_department_ids.includes(department_id))))
  );
}

export interface Detail extends Skill {
  versions: Version[];
}
export interface Workspace {
  teams: Group[];
  departments: Group[];
  user: User;
  capabilities: {
    evaluation: boolean;
    playground: boolean;
    github_import: boolean;
    deliveries: string[];
  };
  request: ReturnType<typeof api>;
  refresh: () => void;
  logout: () => void;
}
export function api(token = "", expire: () => void = () => {}) {
  return async function request<T = unknown>(
    path: string,
    body?: unknown,
    method = body === undefined ? "GET" : "POST",
    expectedArchive?: string,
  ): Promise<T> {
    const response = await fetch("/api" + path, {
      method,
      headers: {
        ...(token ? { Authorization: "Bearer " + token } : {}),
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: JSON.stringify(body),
      redirect: "error",
      cache: "no-store",
    });
    if (!response.ok) {
      if (response.status === 401 && token) expire();
      const detail = (await response.json().catch(() => ({}))).detail;
      const message = Array.isArray(detail)
        ? detail
            .map((item) =>
              [item.loc?.slice(1).join("."), item.msg]
                .filter(Boolean)
                .join(" · "),
            )
            .join(", ")
        : detail;
      throw Error(
        message ||
          (response.status === 403
            ? "Permission denied"
            : "Request failed (" + response.status + ")"),
      );
    }
    if (expectedArchive) {
      if (
        response.headers.get("content-type") !== "application/zip" ||
        response.headers.get("content-disposition") !==
          `attachment; filename="${expectedArchive}"`
      ) {
        throw Error(
          "The download does not match this release. Refresh the page and try again.",
        );
      }
      return (await response.blob()) as T;
    }
    if (response.status === 204) return undefined as T;
    return await response.json();
  };
}
export function filterSkills(
  skills: Skill[],
  query: string,
  team: string,
  status: string,
) {
  const term = query.trim().toLowerCase();
  return skills.filter(
    (s) =>
      (!team || (team === "global" ? !s.team_id : s.team_id === team)) &&
      (!status ||
        (status === "released" ? s.released : s.latest.status === status)) &&
      [s.name, s.slug, s.description].some((v) =>
        v.toLowerCase().includes(term),
      ),
  );
}
export function buildPackage(
  files: { path: string; content: string }[],
  cases: { input: string; expected: string }[],
) {
  const seen = new Set<string>();
  for (const file of files) {
    const path = file.path.toLowerCase();
    if (seen.has(path)) throw Error("Duplicate file path " + file.path);
    seen.add(path);
  }
  return {
    files: Object.fromEntries(files.map((f) => [f.path, f.content])),
    cases: cases.map(({ input, expected }) => {
      const contains = expected
        .split("\n")
        .map((t) => t.trim())
        .filter(Boolean);
      if (!contains.length)
        throw Error("Enter at least one expected phrase per case.");
      return { input, contains };
    }),
  };
}

export async function readTextFile(file: File) {
  if (file.size > 262144) throw Error("Choose a text file up to 256 KiB.");
  return new TextDecoder("utf-8", { fatal: true }).decode(
    await file.arrayBuffer(),
  );
}

export async function replaceCommunityFile(
  picker: { files: ArrayLike<File> | null; value: string },
  update: (text: string | null) => void,
) {
  update(null);
  const file = picker.files?.[0];
  if (!file) return;
  try {
    const text = await readTextFile(file);
    if (!text.trim() || text.includes("\0"))
      throw Error("Choose a nonempty SKILL.md text file.");
    update(text);
  } catch (error) {
    picker.value = "";
    throw error;
  }
}

export async function readFolder(selected: File[]) {
  if (!selected.length || selected.length > 64)
    throw Error("Choose a folder with 1 to 64 files.");
  if (selected.reduce((sum, file) => sum + file.size, 0) > 1024 * 1024)
    throw Error("Choose a folder up to 1 MiB.");
  const root = selected[0].webkitRelativePath.split("/")[0];
  const files = [];
  for (const file of selected) {
    const [folder, ...parts] = file.webkitRelativePath.split("/");
    const path = parts.join("/");
    if (
      !root ||
      root !== folder ||
      !path ||
      path.length > 200 ||
      parts.length > 8 ||
      parts.some(
        (part) =>
          !/^[a-zA-Z0-9_-][a-zA-Z0-9._-]{0,79}$/.test(part) ||
          part.endsWith(".") ||
          /^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/i.test(part),
      )
    )
      throw Error(
        "Folder contains an unsupported path. Choose a skill folder without hidden or reserved names.",
      );
    const content = await readTextFile(file);
    if (content.includes("\0")) throw Error("Choose only UTF-8 text files.");
    files.push({ path, content });
  }
  buildPackage(files, []);
  const main = files.findIndex((f) => f.path === "SKILL.md");
  if (main < 0 || !files[main].content.trim())
    throw Error("Choose a folder with a nonempty SKILL.md at its root.");
  return [...files.splice(main, 1), ...files];
}

export function fileChanges(
  from: Inspection["files"],
  to: Inspection["files"],
) {
  const paths = new Set([...Object.keys(from), ...Object.keys(to)]);
  return [...paths].sort().flatMap((path) => {
    const before = Object.hasOwn(from, path) ? from[path] : undefined;
    const after = Object.hasOwn(to, path) ? to[path] : undefined;
    if (before === after) return [];
    const status =
      before === undefined
        ? "Added"
        : after === undefined
          ? "Removed"
          : "Modified";
    return [{ path, before, after, status }];
  });
}
