import { deviceApproval } from "./device";
import { IdentityLink } from "./federation";
import { useState } from "react";
import { Check, Plus } from "lucide-react";
import { role, type User, type Workspace } from "./model";
import { Refresh, Resource, Title, useAction } from "./ui";
type Props = { w: Workspace };
export function Account({ w }: { w: Workspace }) {
  const u = w.user;
  return (
    <>
      <Title title="My account" description={u.email} />
      <section className="panel stack">
        <h2>{u.name}</h2>
        <strong>{role(u)}</strong>
        <p>
          Departments ·{" "}
          {w.departments
            .filter((d) => u.department_ids.includes(d.id))
            .map((d) => d.name)
            .join(", ") || "Unassigned"}
        </p>
        <p>
          Teams ·{" "}
          {w.teams
            .filter((t) => u.team_ids.includes(t.id))
            .map((t) => t.name)
            .join(", ") || "Unassigned"}
        </p>
        {u.managed_department_ids.length > 0 && (
          <p>
            Manages departments ·{" "}
            {w.departments
              .filter((d) => u.managed_department_ids.includes(d.id))
              .map((d) => d.name)
              .join(", ")}
          </p>
        )}
        {u.managed_team_ids.length > 0 && (
          <p>
            Manages teams ·{" "}
            {w.teams
              .filter((t) => u.managed_team_ids.includes(t.id))
              .map((t) => t.name)
              .join(", ")}
          </p>
        )}
        <a className="button" href="#device">
          Authorize device
        </a>
        <button onClick={w.logout}>Sign out</button>
      </section>
    </>
  );
}
export function Device({ w }: Props) {
  const [done, set] = useState(false),
    [client, choose] = useState("cli"),
    [code, enter] = useState("");
  const { run, feedback, busy } = useAction();
  return (
    <>
      <Title
        title="Authorize device"
        description="This client can read your profile, memberships and released skills, and change My installs. These changes affect your next CLI sync."
      />
      {done ? (
        <section className="panel stack">
          <h2>Device authorized</h2>
          <p>
            Return to your {client.toUpperCase()} client to finish signing in.
          </p>
          <button
            onClick={() => {
              enter("");
              set(false);
            }}
          >
            Authorize another device
          </button>
        </section>
      ) : (
        <form
          className="panel stack"
          onSubmit={(e) => {
            e.preventDefault();
            const approval = deviceApproval(
              client,
              code,
              new FormData(e.currentTarget),
            );
            run(async () => {
              await w.request("/device/approve", approval);
              set(true);
            });
          }}
        >
          <label>
            Client
            <select
              disabled={busy}
              value={client}
              onChange={(e) => choose(e.target.value)}
            >
              <option value="cli">CLI</option>
              <option value="mcp">MCP</option>
            </select>
          </label>
          <label>
            Device code
            <input
              className="mono"
              required
              autoComplete="off"
              disabled={busy}
              value={code}
              onChange={(e) => enter(e.target.value)}
            />
          </label>
          {client === "mcp" && (
            <fieldset className="stack" disabled={busy} key={code}>
              <legend>Optional permissions for this 12-hour session</legend>
              <label className="row">
                <input type="checkbox" name="scope" value="author" />
                Author · Submit or revise my skills, inspect my drafts and
                results, retry checks and send text to the configured AI model
                for drafting or feedback. Submissions can trigger model
                evaluations.
              </label>
              {w.user.is_admin && (
                <label className="row">
                  <input type="checkbox" name="scope" value="reviewer" />
                  Reviewer · Inspect all submissions, read the audit log and
                  approve or reject pending versions. Approval can publish a
                  release and trigger configured integrations.
                </label>
              )}
              {w.user.is_admin && (
                <label className="row">
                  <input type="checkbox" name="scope" value="delete" />
                  Permanent deletion · Allow this client to delete all versions
                  of a skill after exact confirmation.
                </label>
              )}
            </fieldset>
          )}
          <label className="row" key={client + code}>
            <input required type="checkbox" />I started this{" "}
            {client.toUpperCase()} login and verified the code on my device.
          </label>
          {feedback}
          <button disabled={busy} className="primary">
            <Check />
            Authorize {client.toUpperCase()}
          </button>
        </form>
      )}
    </>
  );
}
function GroupForm({
  w,
  kind,
}: {
  w: Workspace;
  kind: "teams" | "departments";
}) {
  const { run, busy, feedback } = useAction();
  const title = kind === "teams" ? "team" : "department";
  return (
    <form
      className="panel stack"
      onSubmit={(e) => {
        e.preventDefault();
        const name = new FormData(e.currentTarget).get("name");
        run(async () => {
          await w.request("/" + kind, { name });
          w.refresh();
        });
      }}
    >
      <h3>{kind === "teams" ? "Teams" : "Departments"}</h3>
      <p>{w[kind].map((g) => g.name).join(" · ") || "None yet"}</p>
      <label>
        New {title} name
        <input required name="name" maxLength={100} />
      </label>
      {feedback}
      <button disabled={busy}>
        <Plus />
        Add {title}
      </button>
    </form>
  );
}
function Member({
  w,
  user,
  close,
}: Props & { user?: User; close: () => void }) {
  const { run, busy, feedback } = useAction();
  const self = user?.id === w.user.id;
  const [departments, setDepartments] = useState(user?.department_ids ?? []);
  const [teams, setTeams] = useState(user?.team_ids ?? []);
  if (user && user.managed_by && user.managed_by !== "local") {
    const save = (fields: { active: boolean } | { password: string }) =>
      run(async () => {
        await w.request("/users/" + user.id, fields, "PATCH");
        w.refresh();
      });
    return (
      <section className="panel stack">
        <h2>{user.name}</h2>
        <p>
          {user.email} · {user.managed_by.toUpperCase()} · {role(user)}
        </p>
        <p>
          Change permissions in Identity &amp; Access. Local suspension
          immediately ends sessions and overrides directory activation. Resuming
          still requires an active account and a matching rule.
        </p>
        {feedback}
        <div className="row">
          <button
            disabled={busy}
            onClick={() => save({ active: !!user.suspended })}
          >
            {user.suspended ? "Resume account" : "Suspend account"}
          </button>
          <button onClick={close}>Back to accounts</button>
        </div>
        {user.managed_by === "scim" && (
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              save({
                password: String(new FormData(e.currentTarget).get("password")),
              });
            }}
          >
            <label>
              New local password
              <input
                type="password"
                name="password"
                required
                minLength={12}
                maxLength={256}
                autoComplete="new-password"
              />
            </label>
            <button disabled={busy}>Reset password and end sessions</button>
          </form>
        )}
      </section>
    );
  }
  const memberships = [
    {
      label: "Department",
      name: "department_ids",
      groups: w.departments,
      selected: departments,
      set: setDepartments,
      managed: user?.managed_department_ids,
    },
    {
      label: "Team",
      name: "team_ids",
      groups: w.teams,
      selected: teams,
      set: setTeams,
      managed: user?.managed_team_ids,
    },
  ];
  async function submit(data: FormData) {
    const fields = {
      name: data.get("name"),
      email: data.get("email"),
      department_ids: data.getAll("department_ids").sort(),
      team_ids: data.getAll("team_ids").sort(),
      managed_team_ids: data.getAll("managed_team_ids").sort(),
      managed_department_ids: data.getAll("managed_department_ids").sort(),
      active: self || data.has("active"),
      is_admin: self || data.has("is_admin"),
      ...(data.get("password") ? { password: data.get("password") } : {}),
    };
    if (user) {
      const changes = Object.fromEntries(
        Object.entries(fields).filter(
          ([key, value]) =>
            JSON.stringify(user[key as keyof User]) !== JSON.stringify(value),
        ),
      );
      if (!Object.keys(changes).length) throw Error("No changes to save.");
      await w.request("/users/" + user.id, changes, "PATCH");
    } else await w.request("/users", fields);
    if (self) w.logout();
    else w.refresh();
  }
  return (
    <form
      className="panel stack"
      onSubmit={(e) => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        run(() => submit(data));
      }}
    >
      <h2>{user ? "Edit account" : "Create account"}</h2>
      <div className="pair">
        <label>
          Name
          <input
            name="name"
            required
            defaultValue={user?.name}
            maxLength={100}
          />
        </label>
        <label>
          Email
          <input
            name="email"
            required
            type="email"
            defaultValue={user?.email}
          />
        </label>
      </div>
      <label>
        {user ? "Reset password (optional)" : "Password"}
        <input
          type="password"
          name="password"
          autoComplete="new-password"
          minLength={12}
          maxLength={256}
          required={!user}
        />
        <span>At least 12 characters</span>
      </label>
      {memberships.map(({ label, name, groups, selected, set }) => (
        <fieldset className="stack" key={name}>
          <legend>{label}s</legend>
          <div className="row">
            {groups.length
              ? groups.map((g) => (
                  <label className="row" key={g.id}>
                    <input
                      type="checkbox"
                      name={name}
                      value={g.id}
                      checked={selected.includes(g.id)}
                      onChange={(e) =>
                        set(
                          e.target.checked
                            ? [...selected, g.id]
                            : selected.filter((id) => id !== g.id),
                        )
                      }
                    />
                    {g.name}
                  </label>
                ))
              : `No ${label.toLowerCase()}s created yet.`}
          </div>
        </fieldset>
      ))}
      <h3>Skill management</h3>
      <p>
        Managers can update skills, retry checks and review submissions in the
        selected groups.
      </p>
      <div className="row">
        {!departments.length &&
          !teams.length &&
          "Select a department or team first."}
        {memberships.map(({ label, name, groups, selected, managed }) =>
          groups
            .filter((g) => selected.includes(g.id))
            .map((g) => (
              <label className="row" key={g.id}>
                <input
                  type="checkbox"
                  name={"managed_" + name}
                  value={g.id}
                  defaultChecked={managed?.includes(g.id)}
                />
                {label} · {g.name}
              </label>
            )),
        )}
      </div>
      <h3>Permissions</h3>
      <div className="row">
        <label className="row">
          <input
            type="checkbox"
            name="active"
            disabled={self}
            defaultChecked={user?.active ?? true}
          />
          Active
        </label>
        <label className="row">
          <input
            type="checkbox"
            name="is_admin"
            disabled={self}
            defaultChecked={user?.is_admin}
          />
          Administrator
        </label>
      </div>
      {user && (
        <p>
          Saving changes signs {self ? "you" : "this user"} out of all sessions.
        </p>
      )}
      {feedback}
      <div className="row">
        <button disabled={busy} className="primary">
          {user ? "Save changes" : "Create account"}
        </button>
        <button type="button" onClick={close}>
          Cancel
        </button>
      </div>
    </form>
  );
}
export function Admin({ w }: Props) {
  const [editing, set] = useState<User | "new">();
  return (
    <>
      <Title
        title="Administration"
        description="Manage local accounts, teams and departments."
      >
        {!editing && (
          <button className="primary" onClick={() => set("new")}>
            <Plus />
            New account
          </button>
        )}
      </Title>
      {editing ? (
        <div className="stack">
          <Member
            w={w}
            user={editing === "new" ? undefined : editing}
            close={() => set(undefined)}
          />
          {editing !== "new" && editing.managed_by !== "scim" && (
            <IdentityLink w={w} user={editing} />
          )}
        </div>
      ) : (
        <div className="stack">
          <section className="panel">
            <h2>Accounts</h2>
            <Resource load={() => w.request<User[]>("/users")}>
              {(users) =>
                users.map((u) => (
                  <div key={u.id} className="between line">
                    <div>
                      <strong>{u.name}</strong>
                      <p>{u.email}</p>
                    </div>
                    <div className="row">
                      <code>
                        {u.managed_by &&
                          u.managed_by !== "local" &&
                          u.managed_by.toUpperCase() + " · "}
                        {u.suspended
                          ? "Suspended"
                          : !u.active
                            ? "Disabled"
                            : u.granted === false
                              ? "No grant"
                              : role(u)}
                      </code>
                      <button
                        aria-label={"Edit " + u.name}
                        onClick={() => set(u)}
                      >
                        Edit
                      </button>
                    </div>
                  </div>
                ))
              }
            </Resource>
          </section>
          <div className="pair">
            <GroupForm w={w} kind="teams" />
            <GroupForm w={w} kind="departments" />
          </div>
        </div>
      )}
    </>
  );
}
type Event = {
  id: string;
  action: string;
  detail: string;
  created_at: string;
  user_id: string | null;
};
export function Audit({ w }: Props) {
  return (
    <>
      <Title
        title="Audit log"
        description="Up to 500 recent events, newest first."
      >
        <Refresh refresh={w.refresh} />
      </Title>
      <Resource
        load={() =>
          Promise.all([
            w.request<Event[]>("/audit"),
            w.request<User[]>("/users"),
          ])
        }
      >
        {([events, users]) => (
          <section className="panel">
            {events.length ? (
              events.map((e) => (
                <div className="line" key={e.id}>
                  <div className="between">
                    <strong>{e.action}</strong>
                    <code>{new Date(e.created_at).toLocaleString()}</code>
                  </div>
                  <p>
                    {users.find((u) => u.id === e.user_id)?.email ||
                      e.user_id ||
                      "System"}{" "}
                    · {e.detail}
                  </p>
                </div>
              ))
            ) : (
              <p>No events recorded yet.</p>
            )}
          </section>
        )}
      </Resource>
    </>
  );
}
