import { useState } from "react";
import type { Workspace, Group, Skill } from "./model";
import { Resource } from "./ui";
export function Groups({ w }: { w: Workspace }) {
  const [search, set] = useState("");
  return (
    <section className="stack">
      <h1>Teams and departments</h1>
      <label>
        Find a group
        <input
          type="search"
          value={search}
          onChange={(e) => set(e.target.value)}
        />
      </label>
      <Resource
        load={() =>
          Promise.all([
            w.request<
              (Group & { kind: "team" | "department"; managers: string[] })[]
            >("/groups"),
            w.request<Skill[]>("/skills"),
            w.request<Skill[]>("/installs"),
          ])
        }
      >
        {([groups, skills, installed]) => {
          const matches = groups.filter((g) =>
            g.name.toLowerCase().includes(search.toLowerCase()),
          );
          return matches.length ? (
            <>
              {matches.map((g) => {
                const list = skills.filter(
                  (s) =>
                    s.released &&
                    (g.kind === "team" ? s.team_id : s.department_id) === g.id,
                );
                return (
                  <article className="panel stack" key={g.kind + g.id}>
                    <small>{g.kind}</small>
                    <h2>{g.name}</h2>
                    <p>Managers · {g.managers.join(", ") || "None assigned"}</p>
                    {!list.length && <p>No visible releases.</p>}
                    {list.map((s) => (
                      <a href={"#skill/" + s.slug} key={s.slug}>
                        {s.slug} · {s.released?.version}
                        {installed.some((i) => i.slug === s.slug)
                          ? " · In my installs"
                          : ""}
                      </a>
                    ))}
                  </article>
                );
              })}
            </>
          ) : (
            <p>No matching groups.</p>
          );
        }}
      </Resource>
    </section>
  );
}
