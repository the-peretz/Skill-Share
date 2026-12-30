import { useState } from "react";
import type { Workspace } from "./model";
import { Resource, useAction, Visible } from "./ui";
type Source = {
  id: string;
  repo: string;
  path: string;
  digest: string;
  state: string;
  mine: boolean;
};
export function Community({
  w,
  apply,
}: {
  w: Workspace;
  apply: (text: string, id: string) => void;
}) {
  const root = "/community/sources";
  const [epoch, reload] = useState(0),
    [preview, set] = useState<{ id: string; content: string }>();
  const { run, busy, feedback } = useAction();
  function update(path: string, data: object = {}) {
    run(async () => {
      await w.request(root + path, data);
      set(undefined);
      reload((v) => v + 1);
    });
  }
  return (
    <details className="panel">
      <summary>Shared public sources</summary>
      <p>
        Suggest a public skill for independent administrator review. Check its
        license before reuse. Importing replaces your instructions. Every
        submission goes through release checks.
      </p>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          update("", Object.fromEntries(new FormData(e.currentTarget)));
        }}
      >
        <label>
          Repository
          <input name="repo" placeholder="owner/project" required />
        </label>
        <label>
          File path
          <input name="path" defaultValue="SKILL.md" required />
        </label>
        <button disabled={busy}>Suggest source</button>
      </form>
      {feedback}
      <Resource key={epoch} load={() => w.request<Source[]>(root)}>
        {(items) => (
          <div className="stack">
            {!items.length && <p>No sources available.</p>}
            {items.map((item) => {
              const path = "/" + item.id;
              return (
                <article key={item.id}>
                  <h3>
                    {item.repo}/{item.path}
                  </h3>
                  <p>
                    {item.state} · SHA-256 <code>{item.digest}</code>
                  </p>
                  <button
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        set(undefined);
                        const { content } = await w.request<{
                          content: string;
                        }>(root + path);
                        set({ id: item.id, content });
                      })
                    }
                  >
                    Inspect source
                  </button>
                  {(item.mine || w.user.is_admin) && (
                    <button
                      disabled={busy}
                      onClick={() => update(path + "/withdraw")}
                    >
                      Withdraw
                    </button>
                  )}
                  {preview?.id === item.id && (
                    <>
                      <pre>
                        <Visible text={preview.content} />
                      </pre>
                      {item.state === "approved" ? (
                        <button
                          disabled={busy}
                          onClick={() =>
                            run(async () => {
                              const { content } = await w.request<{
                                content: string;
                              }>(root + path);
                              apply(content, item.id);
                            })
                          }
                        >
                          Use instructions
                        </button>
                      ) : (
                        w.user.is_admin &&
                        !item.mine && (
                          <>
                            <button
                              disabled={busy}
                              onClick={() => update(path + "/approve")}
                            >
                              Approve source
                            </button>
                            <button
                              disabled={busy}
                              onClick={() => update(path + "/reject")}
                            >
                              Reject source
                            </button>
                          </>
                        )
                      )}
                    </>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </Resource>
    </details>
  );
}
