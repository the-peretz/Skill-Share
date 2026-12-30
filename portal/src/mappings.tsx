import { useState } from "react";
import type { Workspace, User } from "./model";
import { Options, useAction } from "./ui";

export type Rule = {
  group: string;
  team: string | null;
  department: string | null;
  manager: boolean;
  admin: boolean;
};
type Policy = {
  mode: string;
  rules: Rule[];
  group_claim: string;
  binding_claim: string;
  create_users: boolean;
  allow_multiple_departments: boolean;
  enroll: string[];
  release: string[];
  confirm_admin: boolean;
  confirm_binding: boolean;
  revision: number;
};
export type PolicyStatus = Policy & {
  groups: { id: string; display_name: string }[];
};
type Preview = {
  preview: string;
  changes: {
    id: string;
    email: string;
    before: string;
    after: string;
    reason: string;
    matched: string[];
  }[];
};

export function permission(w: Workspace, r: Rule) {
  return [
    r.admin && "Administrator",
    r.manager ? "Manager" : (r.team || r.department) && "Member",
    w.teams.find((t) => t.id === r.team)?.name,
    w.departments.find((d) => d.id === r.department)?.name,
  ]
    .filter(Boolean)
    .join(" · ");
}

export function Mappings({
  w,
  policy,
  users,
}: {
  w: Workspace;
  policy: PolicyStatus;
  users: User[];
}) {
  const { groups, ...initial } = policy;
  const [p, set] = useState<Policy>({
    ...initial,
    // Send only changes: accounts left out keep their current control.
    enroll: [],
    release: [],
    confirm_admin: false,
    confirm_binding: false,
  });
  const [preview, show] = useState<Preview>();

  const { feedback, busy, run } = useAction();
  const oidc = p.mode === "oidc";
  function update(fields: Partial<Policy>) {
    show(undefined);

    set({ ...p, ...fields });
  }
  function signsInAgain(c: Preview["changes"][number]) {
    return c.before === "oidc" && c.after === "oidc";
  }
  const again = preview?.changes.filter(signsInAgain) ?? [];
  function edit(index: number, change: Partial<Rule>) {
    update({
      rules: p.rules.map((r, i) => (i === index ? { ...r, ...change } : r)),
      confirm_admin: false,
    });
  }
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        run(async () => {
          show(undefined);
          show(await w.request<Preview>("/access/policy", p));
        });
      }}
    >
      <fieldset className="stack" disabled={busy}>
        <section className="panel stack">
          <label>
            Access mode
            <select
              value={p.mode}
              onChange={(e) => {
                const mode = e.target.value;
                const keep = [mode, p.mode].every((m) =>
                  ["combined", "scim"].includes(m),
                );
                update({
                  mode,
                  rules: keep ? p.rules : [],
                  group_claim: mode === "oidc" ? initial.group_claim : "groups",
                  create_users: false,
                  allow_multiple_departments:
                    keep && p.allow_multiple_departments,
                  binding_claim: "",
                  confirm_binding: false,
                  confirm_admin: false,
                  enroll: [],
                  release: [],
                });
              }}
            >
              <option value="manual">Manual access</option>
              <option value="combined">OIDC + SCIM (recommended)</option>
              <option value="oidc">OIDC only</option>
              <option value="scim">SCIM with local sign-in</option>
            </select>
          </label>
          {p.mode === "manual" ? (
            <p>
              Administrators assign permissions in Administration. Switching to
              manual clears managed grants and requires new local passwords.
            </p>
          ) : (
            <>
              <p>
                Managed accounts need a matching group. Management includes
                membership. Sessions expire within an hour of authentication.
              </p>
              <label className="row">
                <input
                  type="checkbox"
                  checked={p.allow_multiple_departments}
                  onChange={(e) =>
                    update({ allow_multiple_departments: e.target.checked })
                  }
                />
                Allow membership in multiple departments
              </label>
              <p>
                {p.allow_multiple_departments
                  ? "Accounts join all matching departments and manage only those with a management rule."
                  : "Accounts matching more than one department are denied access."}
              </p>
            </>
          )}
          {p.mode === "combined" && (
            <>
              <p>
                SCIM controls accounts and memberships. Link verified subjects
                in Administration or test a signed identifier against SCIM
                externalId under Provider.
              </p>
              <label>
                Automatic binding claim (optional)
                <input
                  value={p.binding_claim}
                  onChange={(e) =>
                    update({
                      binding_claim: e.target.value,
                      confirm_binding: false,
                    })
                  }
                />
              </label>
              {p.binding_claim && (
                <label className="row">
                  <input
                    required
                    type="checkbox"
                    checked={p.confirm_binding}
                    onChange={(e) =>
                      update({ confirm_binding: e.target.checked })
                    }
                  />
                  I verified that both channels use the same unique, immutable
                  ID.
                </label>
              )}
            </>
          )}
          {oidc && (
            <>
              <label>
                Group claim path
                <input
                  required
                  value={p.group_claim}
                  onChange={(e) => update({ group_claim: e.target.value })}
                />
              </label>
              <label className="row">
                <input
                  type="checkbox"
                  checked={p.create_users}
                  onChange={(e) => update({ create_users: e.target.checked })}
                />
                Create accounts on first login with a verified email and mapped
                group
              </label>
              <h3>Enroll linked accounts</h3>
              <p>
                Select accounts linked in Administration to enroll them. Clear
                an enrolled account to return it to local control.
              </p>
              <div className="row">
                {users
                  .filter(
                    (u) =>
                      u.managed_by === "oidc" ||
                      (!u.is_admin && (u.managed_by ?? "local") === "local"),
                  )
                  .map((u) => {
                    const field =
                      u.managed_by === "oidc" ? "release" : "enroll";
                    const listed = p[field].includes(u.id);
                    return (
                      <label className="row" key={u.id}>
                        <input
                          type="checkbox"
                          checked={field === "release" ? !listed : listed}
                          onChange={() =>
                            update({
                              [field]: listed
                                ? p[field].filter((id) => id !== u.id)
                                : [...p[field], u.id],
                            })
                          }
                        />
                        {u.email}
                      </label>
                    );
                  })}
              </div>
            </>
          )}
        </section>
        {p.mode !== "manual" && (
          <section className="panel stack">
            <h2>Group mappings</h2>
            <p>
              {oidc
                ? "Match the exact case-sensitive value from the signed group claim."
                : "Mappings use SCIM resource IDs. Renaming a group preserves access. Deleting it removes the mapping."}
            </p>
            {!oidc && !groups.length && (
              <p>Sync groups in Provisioning before adding a mapping.</p>
            )}
            {p.rules.map((r, i) => (
              <div className="stack inset" key={i}>
                <div className="between">
                  <h3>Rule {i + 1}</h3>
                  <button
                    type="button"
                    onClick={() =>
                      update({
                        rules: p.rules.filter((_, j) => j !== i),
                        confirm_admin: false,
                      })
                    }
                  >
                    Remove rule
                  </button>
                </div>
                {oidc ? (
                  <label>
                    Group value
                    <input
                      required
                      maxLength={255}
                      value={r.group}
                      onChange={(e) => edit(i, { group: e.target.value })}
                    />
                  </label>
                ) : (
                  <label>
                    SCIM group
                    <select
                      required
                      value={r.group}
                      onChange={(e) => edit(i, { group: e.target.value })}
                    >
                      <option value="">Choose a group</option>
                      {groups.map((g) => (
                        <option key={g.id} value={g.id}>
                          {g.display_name} · {g.id}
                        </option>
                      ))}
                    </select>
                    <span>{r.group}</span>
                  </label>
                )}
                <div className="pair">
                  <label>
                    Team
                    <select
                      value={r.team || ""}
                      onChange={(e) =>
                        edit(i, { team: e.target.value || null })
                      }
                    >
                      <option value="">None</option>
                      <Options groups={w.teams} />
                    </select>
                  </label>
                  <label>
                    Department
                    <select
                      value={r.department || ""}
                      onChange={(e) =>
                        edit(i, { department: e.target.value || null })
                      }
                    >
                      <option value="">None</option>
                      <Options groups={w.departments} />
                    </select>
                  </label>
                </div>
                <div className="row">
                  <label className="row">
                    <input
                      type="checkbox"
                      checked={r.manager}
                      onChange={(e) => edit(i, { manager: e.target.checked })}
                    />
                    Manage selected scopes
                  </label>
                  {oidc && (
                    <label className="row">
                      <input
                        type="checkbox"
                        checked={r.admin}
                        onChange={(e) => edit(i, { admin: e.target.checked })}
                      />
                      Administrator
                    </label>
                  )}
                </div>
              </div>
            ))}
            <button
              type="button"
              disabled={!oidc && !groups.length}
              onClick={() =>
                update({
                  rules: [
                    ...p.rules,
                    {
                      group: "",
                      team: null,
                      department: null,
                      admin: false,
                      manager: false,
                    },
                  ],
                })
              }
            >
              Add mapping
            </button>
            {p.rules.some((r) => r.admin) && (
              <label className="row">
                <input
                  required
                  type="checkbox"
                  checked={p.confirm_admin}
                  onChange={(e) => update({ confirm_admin: e.target.checked })}
                />
                I confirm administrator access for members of the selected
                groups.
              </label>
            )}
          </section>
        )}
        <div className="row">
          <button className={preview ? "" : "primary"}>Preview changes</button>
        </div>
      </fieldset>
      {feedback}
      {preview && (
        <section className="panel stack">
          <h2>Impact preview</h2>
          {p.mode !== "manual" && (
            <p>
              {p.allow_multiple_departments
                ? "Grant all matching departments."
                : "Deny conflicting departments."}
              {oidc && " Department grants are determined at the next sign-in."}
            </p>
          )}
          <p>
            {preview.changes.length
              ? "Applying ends all sessions for these accounts. Moving to local or SCIM-only sign-in requires a fresh password. Previous subjects are reserved for manual relinking to the same account."
              : "No existing accounts affected."}
          </p>
          {preview.changes
            .filter((c) => !signsInAgain(c))
            .map((c) => (
              <div key={c.id}>
                <strong>{c.email}</strong>
                <p>
                  {c.before} → {c.after} · {c.reason}
                </p>
                {p.rules
                  .filter((r) => c.matched.includes(r.group))
                  .map((r, i) => (
                    <p key={i}>
                      {groups.find((g) => g.id === r.group)?.display_name ||
                        r.group}{" "}
                      · {permission(w, r)}
                    </p>
                  ))}
              </div>
            ))}
          {again.length > 0 && (
            <details>
              <summary>
                {again.length === 1
                  ? "1 enrolled account signs in again"
                  : again.length + " enrolled accounts sign in again"}
              </summary>
              {again.map((c) => (
                <p key={c.id}>{c.email}</p>
              ))}
            </details>
          )}
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await w.request("/access/policy", {
                  ...p,
                  preview: preview.preview,
                });
                w.refresh();
              })
            }
          >
            Apply changes
          </button>
        </section>
      )}
    </form>
  );
}
