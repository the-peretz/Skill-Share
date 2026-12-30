import { useState } from "react";
import type { Workspace } from "./model";
import { Badge, Refresh, Resource, Title, useAction, Visible } from "./ui";

export function Assistance({
  w,
  instructions,
  apply,
}: {
  w: Workspace;
  instructions?: string;
  apply?: (text: string) => void;
}) {
  const [prompt, setPrompt] = useState("");
  const [output, setOutput] = useState("");
  const { busy, feedback, run } = useAction();
  const text = instructions ?? prompt;
  const generate = !!apply;
  return (
    <div className="inset stack">
      <h3>{generate ? "Draft with AI" : "AI review of SKILL.md"}</h3>
      {generate && (
        <label>
          What should this skill do?
          <textarea
            maxLength={4096}
            rows={2}
            value={prompt}
            disabled={busy}
            onChange={(e) => {
              setPrompt(e.target.value);
              setOutput("");
            }}
          />
        </label>
      )}
      <p>
        {w.capabilities.evaluation ? (
          `The configured model receives ${generate ? "your prompt" : "SKILL.md"}. Check its suggestions before use. This action never approves a release.`
        ) : w.user.is_admin ? (
          <a className="gateway-link" href="#gateway">
            Configure the LLM gateway
          </a>
        ) : (
          "Ask an administrator to configure the LLM gateway."
        )}
      </p>
      <button
        type="button"
        disabled={!w.capabilities.evaluation || !text.trim() || busy}
        onClick={() =>
          run(async () => {
            setOutput("");
            const result = await w.request<{ output: string }>("/assist", {
              action: generate ? "generate" : "review",
              text,
            });
            setOutput(result.output);
          })
        }
      >
        {busy ? "Working…" : generate ? "Generate draft" : "Request AI review"}
      </button>
      {feedback}
      {output && (
        <>
          <pre>
            <Visible text={output} />
          </pre>
          {apply && (
            <button
              type="button"
              onClick={() => {
                apply(output);
                setOutput("");
              }}
            >
              Replace SKILL.md with draft
            </button>
          )}
        </>
      )}
    </div>
  );
}

export function GithubPreview({
  w,
  upload,
  replace,
}: {
  w: Workspace;
  upload: ReturnType<typeof useAction>;
  replace: (text: string | null) => void;
}) {
  const [repo, setRepo] = useState("");
  const [path, setPath] = useState("SKILL.md");
  return (
    <section className="panel stack">
      <h2>Public GitHub repository</h2>
      <p>
        Preview only SKILL.md from the default branch. Check its license and
        inspect the text in Package files before submitting.
      </p>
      <div className="pair">
        <label>
          Owner/repository
          <input
            disabled={upload.busy}
            value={repo}
            placeholder="owner/repository"
            onChange={(e) => {
              replace(null);
              setRepo(e.target.value);
            }}
          />
        </label>
        <label>
          File path
          <input
            disabled={upload.busy}
            value={path}
            onChange={(e) => {
              replace(null);
              setPath(e.target.value);
            }}
          />
        </label>
      </div>
      <button
        type="button"
        disabled={upload.busy || !repo || !path}
        onClick={() =>
          upload.run(async () => {
            replace(null);
            const preview = await w.request<{ content: string }>(
              "/community/github",
              { repo, path },
            );
            replace(preview.content);
          })
        }
      >
        {upload.busy ? "Loading…" : "Preview in Package files"}
      </button>
      {upload.feedback}
    </section>
  );
}

type Delivery = {
  id: number;
  slug: string;
  version: string;
  channel: string;
  status: string;
  attempts: number;
  available: boolean;
};
export function Deliveries({ w }: { w: Workspace }) {
  const { busy, feedback, run } = useAction();
  return (
    <>
      <Title
        title="Release deliveries"
        description="Configure release destinations and retry failed deliveries. Delivery failures leave local releases available."
      >
        <Refresh refresh={w.refresh} />
      </Title>
      <p>Enabled services · {w.capabilities.deliveries.join(", ") || "None"}</p>
      {feedback}
      <Resource load={() => w.request<Hooks>("/notifications")}>
        {(config) => <Notifications w={w} config={config} />}
      </Resource>
      <Resource load={() => w.request<Plugins>("/plugins")}>
        {(config) => <PluginMappings w={w} config={config} />}
      </Resource>
      <h2>Delivery history</h2>
      <Resource load={() => w.request<Delivery[]>("/deliveries")}>
        {(rows) =>
          rows.length ? (
            <div className="stack">
              {rows.map((row) => (
                <section key={row.id} className="panel stack">
                  <div className="between">
                    <a href={"#skill/" + row.slug}>
                      {row.slug} · {row.version}
                    </a>
                    <Badge value={row.status} />
                  </div>
                  <p>
                    {row.channel} · Attempts {row.attempts}
                  </p>
                  {!row.available && row.status === "failed" && (
                    <small>Original destination unavailable</small>
                  )}
                  {row.status === "failed" && (
                    <button
                      disabled={!row.available || busy}
                      onClick={() =>
                        run(async () => {
                          await w.request(
                            "/deliveries/" + row.id + "/retry",
                            {},
                          );
                          w.refresh();
                        })
                      }
                    >
                      Retry delivery
                    </button>
                  )}
                </section>
              ))}
            </div>
          ) : (
            <p>No deliveries yet.</p>
          )
        }
      </Resource>
    </>
  );
}

type Hooks = { enabled: boolean; configured: string[] };

function Notifications({ w, config }: { w: Workspace; config: Hooks }) {
  const { run, busy, feedback, clearError } = useAction();
  const [id, select] = useState(w.departments[0]?.id ?? "");
  const [notice, show] = useState("");
  const path = "/notifications/" + id;
  const saved = config.configured.includes(id);
  return (
    <section className="panel stack">
      <h2>Department Slack notifications</h2>
      <p>
        Announce the slug and version of releases restricted to this department.
        Use a private channel limited to department members. Team-restricted
        releases are excluded.
      </p>
      {!config.enabled && (
        <p>
          Ask the operator to set DEPARTMENT_SLACK_ENABLED=true to enable
          delivery.
        </p>
      )}
      {id ? (
        <>
          <label>
            Department
            <select
              value={id}
              disabled={busy}
              onChange={(e) => {
                select(e.target.value);
                clearError();
                show("");
              }}
            >
              {w.departments.map((d) => (
                <option value={d.id} key={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
          {config.enabled && (
            <form
              key={id}
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                const form = e.currentTarget;
                const url = new FormData(form).get("hook");
                run(async () => {
                  show("");
                  await w.request(path, { url });
                  form.reset();
                  w.refresh();
                });
              }}
            >
              <label>
                Slack incoming webhook
                <input
                  type="password"
                  name="hook"
                  autoComplete="new-password"
                  required
                  maxLength={512}
                  disabled={busy}
                />
              </label>
              <button disabled={busy}>
                {saved ? "Replace webhook" : "Save webhook"}
              </button>
            </form>
          )}
          {saved && (
            <div className="row">
              {config.enabled && (
                <button
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      show("");
                      await w.request(path + "/test", {});
                      show("Test message sent.");
                    })
                  }
                >
                  Send test
                </button>
              )}
              <button
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    show("");
                    await w.request(path, undefined, "DELETE");
                    w.refresh();
                  })
                }
              >
                Remove webhook
              </button>
            </div>
          )}
        </>
      ) : (
        <p>Add a department first.</p>
      )}
      {feedback}
      {notice && <p role="status">{notice}</p>}
    </section>
  );
}

type Release = {
  slug: string;
  version: string;
  version_id: string;
  repo: string | null;
  prefix: string | null;
};
type Plugins = {
  default: string | null;
  repositories: string[];
  releases: Release[];
};
function PluginTarget({
  w,
  config,
  item,
}: {
  w: Workspace;
  config: Plugins;
  item: Release;
}) {
  const { run, busy, feedback } = useAction();
  const [repo, setRepo] = useState(item.repo ?? config.default ?? "");
  const [prefix, setPrefix] = useState(item.prefix ?? "skills");
  const [preview, setPreview] = useState("");
  const [notice, show] = useState("");
  const path = "/plugins/" + item.slug;
  const target = { repo, prefix, version_id: item.version_id };
  const saved =
    repo === (item.repo ?? config.default) &&
    prefix === (item.prefix ?? "skills");
  return (
    <div className="stack">
      <label>
        Destination repository
        <select
          disabled={busy}
          value={repo}
          onChange={(e) => {
            setRepo(e.target.value);
            setPreview("");
            show("");
          }}
        >
          {!config.repositories.includes(repo) && (
            <option disabled value={repo}>
              Unavailable
            </option>
          )}
          {config.repositories.map((r) => (
            <option key={r}>{r}</option>
          ))}
        </select>
      </label>
      <label>
        Plugin folder
        <input
          value={prefix}
          disabled={busy}
          maxLength={160}
          onChange={(e) => {
            setPrefix(e.target.value);
            setPreview("");
            show("");
          }}
        />
      </label>
      <button
        disabled={busy}
        onClick={() =>
          run(async () => {
            const result = await w.request<{ path: string }>(
              path + "/preview",
              target,
            );
            setPreview(result.path);
          })
        }
      >
        Preview destination
      </button>
      {preview && (
        <>
          <code>
            {repo}/{preview}
          </code>
          {saved ? (
            <button
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await w.request(path + "/republish", target);
                  show(
                    "Request accepted. Existing deliveries are reused. Refresh to see status.",
                  );
                })
              }
            >
              Republish to GitHub
            </button>
          ) : (
            <button
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await w.request(path, target);
                  w.refresh();
                })
              }
            >
              Save for future releases
            </button>
          )}
        </>
      )}
      {feedback}
      {notice && <p role="status">{notice}</p>}
    </div>
  );
}
function PluginMappings({ w, config }: { w: Workspace; config: Plugins }) {
  const [slug, choose] = useState(config.releases[0]?.slug);
  const item = config.releases.find((r) => r.slug === slug);
  return (
    <section className="panel stack">
      <h2>GitHub plugin destinations</h2>
      <p>
        Only unrestricted releases qualify. Check the repository audience and
        license before sending all package files in a pull request.
      </p>
      {!config.default ? (
        <p>Ask your operator to enable GitHub sync.</p>
      ) : item ? (
        <>
          <label>
            Current release
            <select value={slug} onChange={(e) => choose(e.target.value)}>
              {config.releases.map((r) => (
                <option key={r.slug} value={r.slug}>
                  {r.slug} · {r.version}
                </option>
              ))}
            </select>
          </label>
          <PluginTarget w={w} config={config} key={slug} item={item} />
        </>
      ) : (
        <p>No eligible releases.</p>
      )}
    </section>
  );
}
