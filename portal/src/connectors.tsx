import { useState } from "react";
import type { Workspace } from "./model";
import { Badge, Refresh, Resource, Title, useAction } from "./ui";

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
          <pre>{output}</pre>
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
        description="Only releases visible to the whole workspace qualify. A failed delivery leaves the local release available."
      >
        <Refresh refresh={w.refresh} />
      </Title>
      <p>Enabled services · {w.capabilities.deliveries.join(", ") || "None"}</p>
      {feedback}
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
                  {!row.available && row.status !== "delivered" && (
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
