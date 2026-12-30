import { useCatalogControls, type Mode } from "./catalog-state";
import { Assistance } from "./connectors";
import { useState } from "react";
import {
  ArrowLeft,
  ArrowUpRight,
  Box,
  Check,
  Download,
  FileCode,
  FolderOpen,
  Globe2,
  Plus,
  Search,
  Trash2,
  X,
} from "lucide-react";
import {
  filterSkills,
  fileChanges,
  canReview,
  role,
  type Workspace,
  type Skill,
  type Inspection,
  type Detail,
} from "./model";
import {
  Badge,
  ModelNotice,
  Options,
  Refresh,
  Resource,
  SubmitLink,
  Title,
  useAction,
  Visible,
} from "./ui";
import { Editor } from "./editor";

type Subscription = Skill & {
  install_sources?: string[];
  update_from?: string | null;
};
type CatalogProps = { w: Workspace; mode: Mode };
function scope(w: Workspace, s: Skill) {
  return (
    [
      w.teams.find((t) => t.id === s.team_id)?.name,
      w.departments.find((t) => t.id === s.department_id)?.name,
    ]
      .filter(Boolean)
      .join(" / ") || "Everyone"
  );
}
export function Catalog({ w, mode }: CatalogProps) {
  return (
    <Resource
      load={() =>
        w.request<Subscription[]>(mode === "installs" ? "/installs" : "/skills")
      }
    >
      {(skills) => <Listing w={w} mode={mode} skills={skills} />}
    </Resource>
  );
}
function Listing({
  w,
  mode,
  skills,
}: CatalogProps & { skills: Subscription[] }) {
  const { controls, patch, reset } = useCatalogControls(mode);
  const { query, status, updatesOnly } = controls;
  const team =
    controls.team === "global" || w.teams.some((t) => t.id === controls.team)
      ? controls.team
      : "";
  const popular = skills.some((s) => s.install_count !== undefined);
  const sort =
    controls.sort === "popular" && !popular ? "recent" : controls.sort;
  const discover = mode === "discover",
    review = mode === "review";
  const updateCount =
    mode === "installs" ? skills.filter((s) => s.update_from).length : 0;
  const list: Subscription[] = filterSkills(
    skills.filter(
      (s) =>
        (!review || canReview(w.user, s)) &&
        (!updatesOnly || Boolean(s.update_from)),
    ),
    query,
    team,
    review ? "pending" : status,
  );
  if (sort === "popular")
    list.sort((a, b) => (b.install_count ?? 0) - (a.install_count ?? 0));
  if (sort === "name") list.sort((a, b) => a.name.localeCompare(b.name));
  const filtered = query || team || status || updatesOnly;
  return (
    <>
      <Title
        title={
          discover ? "Discover skills" : review ? "Review queue" : "My installs"
        }
        description={
          discover
            ? "Explore skills shared across your workspace."
            : review
              ? "Inspect pending versions and their checks before publication."
              : updateCount
                ? "New releases are compared with your account’s last save or download. Download a ZIP or run skill-share sync to update."
                : "Your saved releases. Download a ZIP to use a skill locally."
        }
      >
        <Refresh refresh={w.refresh} />
        {discover && <SubmitLink />}
      </Title>
      {!w.capabilities.evaluation &&
        (review || (discover && w.user.is_admin)) && (
          <ModelNotice admin={w.user.is_admin} />
        )}
      <div className="tools">
        <div className="search">
          <Search />
          <input
            type="search"
            aria-label="Search skills"
            placeholder="Search skills by name or description"
            value={query}
            onChange={(e) => patch({ query: e.target.value })}
          />
        </div>
        <select
          aria-label="Filter team"
          value={team}
          onChange={(e) => patch({ team: e.target.value })}
        >
          <option value="">All teams</option>
          <option value="global">No team</option>
          <Options groups={w.teams} />
        </select>
        {(updateCount > 0 || updatesOnly) && (
          <button
            aria-pressed={updatesOnly}
            className={updatesOnly ? "primary" : undefined}
            onClick={() => patch({ updatesOnly: !updatesOnly })}
          >
            New releases ({updateCount})
          </button>
        )}
        {discover && (
          <select
            aria-label="Filter status"
            value={status}
            onChange={(e) => patch({ status: e.target.value })}
          >
            <option value="">All statuses</option>
            <option value="released">Has release</option>
            <option value="pending">Pending</option>
            <option value="rejected">Rejected</option>
          </select>
        )}
      </div>
      <div className="between results">
        <small>
          {list.length} {list.length === 1 ? "skill" : "skills"}
        </small>
        {(filtered || sort !== "recent") && (
          <button onClick={reset}>Clear filters</button>
        )}
        <select
          aria-label="Sort skills"
          value={sort}
          onChange={(e) => patch({ sort: e.target.value })}
        >
          <option value="recent">Recent first</option>
          {popular && <option value="popular">Most installed</option>}
          <option value="name">Name A–Z</option>
        </select>
      </div>
      {list.length ? (
        <div className="cards">
          {list.map((s) => {
            const previous = mode === "installs" && s.update_from;
            const version = mode === "installs" ? s.released! : s.latest;
            return (
              <a
                key={s.slug}
                className="card panel"
                href={
                  "#skill/" + s.slug + (mode === "discover" ? "" : "/" + mode)
                }
              >
                <div className="between">
                  <div className="row">
                    <span className="tile">
                      <Box />
                    </span>
                    {previous ? (
                      <span className="badge released">New release</span>
                    ) : (
                      <Badge value={version.status} />
                    )}
                  </div>
                  <ArrowUpRight />
                </div>
                <h3>
                  <Visible text={s.name} />
                </h3>
                <p>
                  <Visible text={s.description} />
                </p>
                {mode === "installs" && (
                  <small>
                    {s.install_sources
                      ?.map((source) =>
                        source === "department"
                          ? "Assigned by department"
                          : "Personal",
                      )
                      .join(" · ")}
                  </small>
                )}
                <footer>
                  <span>{scope(w, s)}</span>
                  <code>
                    {previous && `v${previous} → `}v{version.version}
                  </code>
                  {s.install_count !== undefined && (
                    <code title="Installs">
                      <Download /> {s.install_count}
                    </code>
                  )}
                </footer>
              </a>
            );
          })}
        </div>
      ) : updatesOnly && !updateCount ? (
        <section className="panel empty">
          <h2>No new releases</h2>
          <p>
            There are no new releases since your account’s last save or
            download.
          </p>
          <button onClick={reset}>Show all installs</button>
        </section>
      ) : (
        <section className="panel empty">
          <span className="tile">
            <FolderOpen />
          </span>
          <h2>
            {filtered
              ? "No matching skills"
              : discover
                ? "Share the first skill"
                : review
                  ? "No pending reviews"
                  : "No installs yet"}
          </h2>
          <p>
            {filtered
              ? "Try a different search or change your filters."
              : discover
                ? "Start with a SKILL.md file and an example input. Each version goes through scanning, evaluation and review."
                : review
                  ? "New submissions appear here for review."
                  : "Open a released skill and add it to My installs."}
          </p>
          {filtered ? null : discover ? (
            <div className="row">
              <SubmitLink />
              <a className="button" href="#community">
                <Globe2 />
                Import SKILL.md
              </a>
            </div>
          ) : (
            <a className="button" href="#discover">
              Browse skills
            </a>
          )}
        </section>
      )}
    </>
  );
}
export function SkillPage({
  w,
  slug,
  edit,
  source,
}: {
  w: Workspace;
  slug: string;
  edit: boolean;
  source?: string;
}) {
  const path = "/skills/" + slug;
  const origin =
    source === "installs" ||
    (source === "review" && (w.user.is_admin || role(w.user) === "Manager"))
      ? source
      : "discover";
  return (
    <Resource load={() => w.request<Detail>(path)}>
      {(s) =>
        edit && !canReview(w.user, s) && s.owner_id !== w.user.id ? (
          <p role="alert">Owner, manager or administrator access required.</p>
        ) : edit && source && !s.versions.some((v) => v.id === source) ? (
          <p role="alert">Version unavailable.</p>
        ) : edit ? (
          <Resource
            load={() =>
              w.request<Inspection>(
                path + "/versions/" + (source || s.latest.id),
              )
            }
          >
            {(v) => <Editor w={w} base={{ s, v }} />}
          </Resource>
        ) : (
          <Details w={w} s={s} origin={origin} />
        )
      }
    </Resource>
  );
}
function Release({ w, s }: { w: Workspace; s: Skill }) {
  const action = useAction();
  const { slug, released } = s;
  async function download() {
    if (!released) return;
    const filename = slug + "-" + released.version + ".zip";
    const blob = await w.request<Blob>(
      "/skills/" +
        slug +
        "/download?expected_release=" +
        encodeURIComponent(released.id),
      undefined,
      "GET",
      filename,
    );
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  }
  return (
    <section className="panel">
      <div className="between">
        <div>
          <small>Current release</small>
          <h3>v{released?.version}</h3>
        </div>
        <div className="row">
          <Resource load={() => w.request<Subscription[]>("/installs")}>
            {(list) => {
              const sources =
                list.find((item) => item.slug === slug)?.install_sources ?? [];
              const installed = sources.includes("personal");
              return (
                <>
                  {sources.includes("department") && (
                    <small>
                      Assigned on sync, independent of personal installs
                    </small>
                  )}
                  <button
                    disabled={action.busy}
                    onClick={() =>
                      action.run(async () => {
                        await w.request(
                          "/installs/" + slug,
                          undefined,
                          installed ? "DELETE" : "PUT",
                        );
                        w.refresh();
                      })
                    }
                  >
                    {installed ? (
                      <>
                        <Trash2 />
                        Remove from installs
                      </>
                    ) : (
                      <>
                        <Plus />
                        Add to My installs
                      </>
                    )}
                  </button>
                </>
              );
            }}
          </Resource>
          <button
            className="primary"
            disabled={action.busy}
            onClick={() => action.run(download)}
          >
            <Download />
            Download ZIP
          </button>
        </div>
      </div>
      {s.department_id &&
        (w.user.is_admin ||
          w.user.managed_department_ids?.includes(s.department_id)) && (
          <Resource
            load={() => w.request<{ enabled: boolean }>("/assignments/" + slug)}
          >
            {({ enabled }) => (
              <div className="between line">
                <p>
                  Department sync · Only eligible members receive the current
                  release on their next sync. Personal installs are kept.
                </p>
                <button
                  disabled={action.busy}
                  onClick={() =>
                    action.run(async () => {
                      if (
                        !confirm(
                          enabled
                            ? "Stop automatic distribution? Existing local copies remain."
                            : "Assign this skill to eligible department members on their next sync?",
                        )
                      )
                        return;
                      await w.request(
                        "/assignments/" + slug,
                        undefined,
                        enabled ? "DELETE" : "PUT",
                      );
                      w.refresh();
                    })
                  }
                >
                  {enabled ? "Stop assigning" : "Assign to department"}
                </button>
              </div>
            )}
          </Resource>
        )}
      {action.feedback}
    </section>
  );
}
function Details({ w, s, origin }: { w: Workspace; s: Detail; origin: Mode }) {
  const [id, select] = useState(s.latest.id);
  return (
    <>
      <a href={"#" + origin} className="row back">
        <ArrowLeft />
        {
          {
            discover: "Discover",
            installs: "My installs",
            review: "Review queue",
          }[origin]
        }
      </a>
      <Title title={<Visible text={s.name} />}>
        <Refresh refresh={w.refresh} />
        {(canReview(w.user, s) || s.owner_id === w.user.id) && (
          <a className="button" href={"#edit/" + s.slug}>
            <Plus />
            New version
          </a>
        )}
      </Title>
      <div className="stack">
        <div>
          <p>
            <Visible text={s.description} />
          </p>
          <code>
            {s.slug} · {scope(w, s)}
          </code>
        </div>
        {s.released && <Release w={w} s={s} />}
        {w.user.is_admin && <DeleteSkill w={w} slug={s.slug} />}
        <section className="panel stack">
          <div className="between">
            <h2>Version history</h2>
            <select
              aria-label="Version history"
              value={id}
              onChange={(e) => select(e.target.value)}
            >
              {s.versions.map((v) => (
                <option key={v.id} value={v.id}>
                  v{v.version} · {v.status}
                </option>
              ))}
            </select>
          </div>
          <Resource
            key={id}
            load={() =>
              w.request<Inspection>("/skills/" + s.slug + "/versions/" + id)
            }
          >
            {(v) => <Inspect w={w} s={s} v={v} />}
          </Resource>
        </section>
      </div>
    </>
  );
}
function Inspect({ w, s, v }: { w: Workspace; s: Detail; v: Inspection }) {
  const [compare, setCompare] = useState("");
  const [note, setNote] = useState("");
  const [file, select] = useState("SKILL.md");
  const { busy, feedback, run } = useAction();
  const current = s.latest.id === v.id && v.status === "pending";
  function act(decision?: string) {
    run(async () => {
      await w.request(
        "/skills/" +
          s.slug +
          "/versions/" +
          v.id +
          (decision ? "/review" : "/retry"),
        decision ? { decision, feedback: note.trim() || null } : {},
      );
      w.refresh();
    });
  }
  return (
    <>
      <div className="row">
        <Badge value={v.status} />
        <code>{new Date(v.created_at).toLocaleString()}</code>
      </div>
      {v.id !== s.latest.id && (
        <div>
          <h3>
            <Visible text={v.name} />
          </h3>
          <p>
            <Visible text={v.description} />
          </p>
        </div>
      )}
      {v.source && (
        <p>
          Imported from {v.source.repo}/{v.source.path} · SHA-256{" "}
          {v.source.digest}
        </p>
      )}
      {v.changelog && (
        <div>
          <h3>Changelog</h3>
          <pre>
            <Visible text={v.changelog} />
          </pre>
        </div>
      )}
      {v.feedback && (
        <div>
          <h3>Review feedback</h3>
          <pre>
            <Visible text={v.feedback} />
          </pre>
        </div>
      )}
      {s.versions.length > 1 && (
        <div className="between">
          <label>
            Compare with
            <select
              value={compare}
              onChange={(e) => setCompare(e.target.value)}
            >
              <option value="">Choose a version</option>
              {s.versions
                .filter((other) => other.id !== v.id)
                .map((other) => (
                  <option key={other.id} value={other.id}>
                    v{other.version}
                  </option>
                ))}
            </select>
          </label>
          {v.id !== s.latest.id &&
            (canReview(w.user, s) || s.owner_id === w.user.id) && (
              <a className="button" href={"#edit/" + s.slug + "/" + v.id}>
                Restore as new version
              </a>
            )}
        </div>
      )}
      {compare && (
        <Resource
          key={compare}
          load={() =>
            w.request<Inspection>("/skills/" + s.slug + "/versions/" + compare)
          }
        >
          {(before) => <Comparison before={before} after={v} />}
        </Resource>
      )}
      <div className="checks">
        {[
          ["Scan", v.scan],
          ["Evaluation", v.evaluation],
          ["Review", v.decision],
        ].map(([k, value]) => (
          <div key={k}>
            {k} <Badge value={value} />
          </div>
        ))}
      </div>
      {v.reason && <p>{v.reason}</p>}
      {v.scan === "failed" && (
        <p>
          Review the flagged files, remove unsafe content and submit a new
          version. Rotate any exposed credentials.
        </p>
      )}
      {current &&
        [v.evaluation, v.scan].includes("failed") &&
        w.capabilities.evaluation &&
        (s.owner_id === w.user.id || canReview(w.user, s)) && (
          <a className="button" href={"#edit/" + s.slug + "/" + v.id}>
            Repair as new version
          </a>
        )}
      {current && v.decision !== "approved" && v.approval_blocked && (
        <p role="status">{v.approval_blocked}</p>
      )}
      {current && !w.capabilities.evaluation && (
        <ModelNotice admin={w.user.is_admin} />
      )}
      <div className="between">
        <h3 className="row">
          <FileCode />
          Package files
        </h3>
        <select
          aria-label="Inspect file"
          value={file}
          onChange={(e) => select(e.target.value)}
        >
          {Object.keys(v.files).map((path) => (
            <option key={path}>{path}</option>
          ))}
        </select>
      </div>
      <pre>
        <Visible text={v.files[file]} />
      </pre>
      <Assistance key={v.id} w={w} instructions={v.files["SKILL.md"]} />
      <h3>Evaluation cases</h3>
      {v.cases.map((c, i) => (
        <div className="inset" key={i}>
          <div className="between">
            <small>Case {i + 1}</small>
            <Badge
              value={
                v.case_results[i] === undefined
                  ? "unreported"
                  : v.case_results[i]
                    ? "passed"
                    : "failed"
              }
            />
          </div>
          <p>
            <Visible text={c.input} />
          </p>
          <code>
            Must contain{" "}
            <Visible
              text={c.contains.map((t) => JSON.stringify(t)).join(", ")}
            />
          </code>
        </div>
      ))}
      {current && canReview(w.user, s) && (
        <label>
          Review feedback (optional)
          <textarea
            value={note}
            rows={3}
            maxLength={4096}
            onChange={(e) => setNote(e.target.value)}
          />
          <span>Visible to reviewers and, before release, the owner.</span>
        </label>
      )}
      {current && (
        <div className="row">
          {canReview(w.user, s) && (
            <>
              {v.decision !== "approved" && !v.approval_blocked && (
                <button
                  className="primary"
                  disabled={busy}
                  onClick={() => act("approved")}
                >
                  <Check />
                  Approve
                </button>
              )}
              <button disabled={busy} onClick={() => act("rejected")}>
                <X />
                Reject
              </button>
            </>
          )}
          {[v.scan, v.evaluation].some((t) =>
            ["unavailable", "failed", "error"].includes(t),
          ) && (
            <button disabled={busy} onClick={() => act()}>
              Retry checks
            </button>
          )}
        </div>
      )}
      {feedback}
    </>
  );
}

function Comparison({
  before,
  after,
}: {
  before: Inspection;
  after: Inspection;
}) {
  const changes = fileChanges(before.files, after.files);
  const fields = [
    { path: "Name", before: before.name, after: after.name },
    {
      path: "Description",
      before: before.description,
      after: after.description,
    },
    {
      path: "Evaluation cases",
      before: JSON.stringify(before.cases, null, 2),
      after: JSON.stringify(after.cases, null, 2),
    },
  ]
    .filter((field) => field.before !== field.after)
    .map((field) => ({ ...field, status: "Modified" }));
  return (
    <div className="inset stack">
      <h3>
        Changes from v{before.version} to v{after.version}
      </h3>
      {!changes.length && !fields.length && (
        <p>No changes to files, skill details or evaluation cases.</p>
      )}
      {[...fields, ...changes].map(
        ({ path, before: oldContent, after: newContent, status }, i) => (
          <details key={i}>
            <summary>
              {status} · {path}
            </summary>
            <div className="pair">
              {[
                [before.version, oldContent],
                [after.version, newContent],
              ].map(([version, content]) => (
                <div key={version}>
                  <small>v{version}</small>
                  {content === undefined ? (
                    <p>Absent</p>
                  ) : content === "" ? (
                    <p>Empty file</p>
                  ) : (
                    <pre>
                      <Visible text={content} />
                    </pre>
                  )}
                </div>
              ))}
            </div>
          </details>
        ),
      )}
    </div>
  );
}

function DeleteSkill({ w, slug }: { w: Workspace; slug: string }) {
  const [preview, set] = useState<{
    confirmation: string;
    version_id: string;
    versions: number;
  }>();
  const [value, type] = useState("");
  const { run, busy, feedback } = useAction();
  const path = "/skills/" + slug + "/deletion";
  return (
    <details className="panel">
      <summary>Permanent deletion</summary>
      <button
        disabled={busy}
        onClick={() =>
          run(async () => {
            type("");
            set(await w.request(path));
          })
        }
      >
        Preview deletion
      </button>
      {preview && (
        <div className="stack">
          <p>
            All {preview.versions} versions and related source drafts will be
            removed. Pending jobs will be cancelled and stored packages queued
            for deletion. Backups and external copies may remain.
          </p>
          <label>
            Type <code>{preview.confirmation}</code> to confirm
            <input value={value} onChange={(e) => type(e.target.value)} />
          </label>
          <button
            disabled={busy || value !== preview.confirmation}
            onClick={() =>
              run(async () => {
                await w.request(path, {
                  confirmation: value,
                  version_id: preview.version_id,
                });
                location.hash = "discover";
              })
            }
          >
            Permanently delete all versions
          </button>
        </div>
      )}
      {feedback}
    </details>
  );
}
