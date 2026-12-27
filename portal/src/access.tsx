import { useState } from "react";
import type { Workspace, User } from "./model";
import { Resource, Title, Refresh, useAction } from "./ui";
import { Provider, type ProviderStatus } from "./provider";
import { Mappings, type PolicyStatus } from "./mappings";

type Props = { w: Workspace };
function date(value: string | null, fallback = "None") {
  return value ? new Date(value).toLocaleString() : fallback;
}
export function IdentityAccess({ w }: Props) {
  const local = (w.user.managed_by ?? "local") === "local";
  const tabs = local
    ? ["Provider", "Provisioning", "Mappings", "Access", "Activity"]
    : ["Access", "Activity"];
  const [tab, select] = useState(tabs[0]);
  return (
    <>
      <Title
        title="Identity & Access"
        description={
          local
            ? "Connect a directory, assign permissions and trace access to skills."
            : "Inspect skill permissions and workspace activity."
        }
      />
      <div className="stack identity">
        <div
          className="row"
          role="group"
          aria-label="Identity and access sections"
        >
          {tabs.map((t) => (
            <button key={t} aria-pressed={t === tab} onClick={() => select(t)}>
              {t}
            </button>
          ))}
        </div>
        {tab === "Provider" && (
          <Resource load={() => w.request<ProviderStatus>("/access/provider")}>
            {(status) => <Provider w={w} status={status} />}
          </Resource>
        )}
        {tab === "Provisioning" && <Provisioning w={w} />}
        {tab === "Mappings" && (
          <Resource
            load={() =>
              Promise.all([
                w.request<PolicyStatus>("/access/policy"),
                w.request<User[]>("/users"),
              ])
            }
          >
            {([policy, users]) => (
              <Mappings w={w} policy={policy} users={users} />
            )}
          </Resource>
        )}
        {(tab === "Access" || tab === "Activity") && (
          <Reports key={tab} w={w} activity={tab === "Activity"} />
        )}
      </div>
    </>
  );
}
type Scim = {
  enabled: boolean;
  read_only: boolean;
  base_url: string | null;
  operations: string[];
  last_users_get: string | null;
  last_group_sync: string | null;
  last_change: string | null;
  last_error: string | null;
  last_error_at: string | null;
};
function Provisioning({ w }: Props) {
  const path = "/access/scim";
  const [token, reveal] = useState("");
  const [revision, reload] = useState(0);
  const { run, busy, feedback } = useAction();
  function change(action: "generate" | "rotate" | "revoke") {
    if (
      action !== "generate" &&
      !confirm("The current token will immediately stop working. Continue?")
    )
      return;
    run(async () => {
      reveal("");
      if (action === "revoke") await w.request(path, undefined, "DELETE");
      else
        reveal(
          (await w.request<{ token: string }>(path + "/" + action, {})).token,
        );
      reload((v) => v + 1);
    });
  }
  return (
    <>
      {feedback}
      {token && (
        <section className="panel stack">
          <h2>Copy your token now</h2>
          <p>
            Save this bearer token in your directory connector. It appears only
            once.
          </p>
          <label>
            SCIM token
            <input
              className="mono"
              readOnly
              value={token}
              onFocus={(e) => e.target.select()}
            />
          </label>
          <button onClick={() => reveal("")}>Hide token</button>
        </section>
      )}
      <Resource key={revision} load={() => w.request<Scim>(path)}>
        {(s) => (
          <>
            <section className="panel stack">
              <div className="between">
                <h2>SCIM 2.0</h2>
                <code>{s.enabled ? "Enabled" : "Disabled"}</code>
              </div>
              {s.base_url ? (
                <label>
                  SCIM base URL
                  <input
                    readOnly
                    value={s.base_url}
                    onFocus={(e) => e.target.select()}
                  />
                </label>
              ) : (
                <p>
                  Set PUBLIC_ORIGIN to a public HTTPS origin to expose /scim/v2.
                </p>
              )}
              <p>
                {s.enabled ? "Enabled operations" : "Supported operations"} ·{" "}
                {s.operations.join(" · ")}
              </p>
              {s.read_only ? (
                <p>The environment controls this token.</p>
              ) : (
                <div className="row">
                  {s.enabled ? (
                    <>
                      <button disabled={busy} onClick={() => change("rotate")}>
                        Rotate token
                      </button>
                      <button disabled={busy} onClick={() => change("revoke")}>
                        Revoke token
                      </button>
                    </>
                  ) : (
                    <button
                      className="primary"
                      disabled={busy}
                      onClick={() => change("generate")}
                    >
                      Generate token
                    </button>
                  )}
                </div>
              )}
            </section>
            <section className="panel stack">
              <div className="between">
                <h2>Directory activity</h2>
                <Refresh refresh={() => reload((v) => v + 1)} />
              </div>
              <p>
                Run the connection test in your provider, then refresh to verify
                its authenticated GET /Users. Group changes arrive separately.
                Delivery can be delayed. Suspend an account in Administration
                for immediate revocation.
              </p>
              <div>
                {[
                  ["Last GET /Users", s.last_users_get],
                  ["Last group sync", s.last_group_sync],
                  ["Last successful change", s.last_change],
                  ["Last error", s.last_error_at],
                ].map(([label, value]) => (
                  <div key={label} className="between line">
                    <strong>{label}</strong>
                    <code>{date(value)}</code>
                  </div>
                ))}
                {s.last_error && <p role="alert">{s.last_error}</p>}
              </div>
            </section>
            <section className="panel">
              <h3>JumpCloud setup</h3>
              <p>
                Enable group management and assign the groups to sync. Map
                primary email to userName and emails[0].value, full name to
                displayName, account status to active and a unique immutable
                user ID to externalId. Use the same signed ID for automatic OIDC
                binding.
              </p>
            </section>
          </>
        )}
      </Resource>
    </>
  );
}

type EventRecord = {
  id: number;
  action: string;
  email: string | null;
  user_id: string | null;
  created_at: string;
  skill: string | null;
  version: string | null;
  client: string | null;
  detail: string;
};
type RecordAccess = {
  email: string;
  skill: string;
  source: string;
  groups: string[];
  reasons: string[];
  synced_at: string | null;
  expires: string | null;
  installed: boolean;
  release: boolean;
  drafts: boolean;
  reviewer: boolean;
  approve: boolean;
};
type Results = { items: (EventRecord | RecordAccess)[]; next: number | null };
function Reports({ w, activity }: Props & { activity: boolean }) {
  const [filters, filter] = useState<string | undefined>(
    activity ? "" : undefined,
  );
  const [revision, refresh] = useState(0);
  const [pages, setPages] = useState<number[]>([]);
  const cursor = pages.at(-1);
  const path =
    "/access/" +
    (activity ? "activity" : "report") +
    "?" +
    filters +
    (cursor ? "&" + (activity ? "before" : "offset") + "=" + cursor : "");
  return (
    <>
      <form
        className="panel stack"
        onSubmit={(e) => {
          e.preventDefault();
          const params = new URLSearchParams();
          new FormData(e.currentTarget).forEach((val, key) => {
            const v = String(val).trim();
            if (v)
              params.set(
                key,
                ["since", "until"].includes(key)
                  ? new Date(v).toISOString()
                  : v,
              );
          });
          filter(params.toString());
          refresh((v) => v + 1);
          setPages([]);
        }}
      >
        <h2>{activity ? "Workspace activity" : "Effective permissions"}</h2>
        <p>
          {activity
            ? "Downloads record server requests. Local execution cannot be confirmed. Only recorded events appear here."
            : "Choose a user, enter a skill slug or use both. Install records can remain after access ends."}
        </p>
        <div className="pair">
          <label>
            {activity ? "Actor" : "User"}
            <Resource load={() => w.request<User[]>("/users")}>
              {(users) => (
                <select name={activity ? "actor" : "user"}>
                  <option value="">All users</option>
                  {users.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.email} · {u.name}
                    </option>
                  ))}
                </select>
              )}
            </Resource>
          </label>
          <label>
            Skill slug
            <input name="skill" placeholder="All skills" />
          </label>
          {activity && (
            <>
              <label>
                Action
                <input name="action" placeholder="Exact action" />
              </label>
              <div />
              <label>
                From (local time)
                <input type="datetime-local" name="since" />
              </label>
              <label>
                Before (local time)
                <input type="datetime-local" name="until" />
              </label>
            </>
          )}
        </div>
        <div className="row">
          <button className="primary">
            {activity ? "Filter activity" : "Check access"}
          </button>
        </div>
      </form>
      {filters !== undefined && (
        <Resource key={revision + path} load={() => w.request<Results>(path)}>
          {(result) => (
            <section className="panel">
              {!result.items.length && (
                <p>
                  {activity
                    ? "No matching events"
                    : "No matching access records"}
                </p>
              )}
              {result.items.map((r) =>
                "action" in r ? (
                  <div className="line" key={r.id}>
                    <div className="between">
                      <strong>{r.action}</strong>
                      <code>{date(r.created_at)}</code>
                    </div>
                    <p>
                      {[
                        r.email || r.user_id || "System",
                        r.skill,
                        r.version,
                        r.client,
                        r.detail,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                  </div>
                ) : (
                  <div key={r.email + " " + r.skill} className="line">
                    <div className="between">
                      <strong>
                        {r.email} · {r.skill}
                      </strong>
                      <code>
                        {r.release ? "Release allowed" : "No release access"}
                      </code>
                    </div>
                    <p>
                      {r.source === "local"
                        ? "Local grants"
                        : r.source.toUpperCase() +
                          " mapping · " +
                          (r.groups.join(", ") || "No matched groups")}
                    </p>
                    <p>{r.reasons.join(" · ")}</p>
                    <p>
                      Drafts {r.drafts ? "allowed" : "denied"} · Reviewer{" "}
                      {r.reviewer ? "yes" : "no"} · Can approve now{" "}
                      {r.approve ? "yes" : "no"} · Install recorded{" "}
                      {r.installed ? "yes" : "no"}
                    </p>
                    <p>
                      Last sync · {date(r.synced_at)}
                      <br />
                      Latest session expiry ·{" "}
                      {date(r.expires, "No live session")}
                    </p>
                  </div>
                ),
              )}
              {(pages.length > 0 || result.next !== null) && (
                <div className="between">
                  <button
                    disabled={!pages.length}
                    onClick={() => setPages(pages.slice(0, -1))}
                  >
                    Previous
                  </button>
                  <code>Page {pages.length + 1}</code>
                  <button
                    disabled={result.next === null}
                    onClick={() =>
                      result.next !== null && setPages([...pages, result.next])
                    }
                  >
                    Next
                  </button>
                </div>
              )}
            </section>
          )}
        </Resource>
      )}
    </>
  );
}
