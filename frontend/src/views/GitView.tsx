import { FilePlus2, FileDiff, GitBranch, GitCommitHorizontal, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Button, Card, EmptyState, PageHeader, Pill } from "../components/ui";
import { apiFetch, errorText, postJson } from "../lib/api";
import { useWorkbench } from "../lib/workbench";

type Commit = { hash: string; message: string; author: string; time: string };

export function GitView() {
  const { ws, git, refreshGit, notify } = useWorkbench();
  const [commits, setCommits] = useState<Commit[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  // Git works on the saved project (its ID is "owner/name" in accounts mode).
  const name = (ws.projectId ?? "").trim();
  const label = ws.projectName.trim();

  async function loadLog() {
    if (!name) return;
    try {
      const data = await apiFetch(`/git/log?project_name=${encodeURIComponent(name)}`);
      setCommits(data.commits || []);
    } catch {
      setCommits([]);
    }
  }

  useEffect(() => {
    let cancelled = false;
    if (name) {
      apiFetch(`/git/log?project_name=${encodeURIComponent(name)}`)
        .then((data) => !cancelled && setCommits(data.commits || []))
        .catch(() => !cancelled && setCommits([]));
    }
    return () => {
      cancelled = true;
    };
  }, [name, git?.commits_count]);

  async function init() {
    setBusy(true);
    try {
      const data = await postJson("/git/init", { project_name: name });
      notify(data.message, "success");
      await refreshGit();
    } catch (error) {
      const text = errorText(error);
      notify(text.includes("not found") ? "Save the project first, then initialize Git." : text, "error");
    } finally {
      setBusy(false);
    }
  }

  async function commit() {
    if (!message.trim()) return;
    setBusy(true);
    try {
      const data = await postJson("/git/commit", { project_name: name, message });
      if (!data.success) throw new Error(data.message);
      notify(data.message, "success");
      setMessage("");
      await refreshGit();
      await loadLog();
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setBusy(false);
    }
  }

  const changes = git?.is_repo ? [...new Set([...git.staged, ...git.modified])] : [];

  return (
    <div className="view">
      <PageHeader
        icon={GitBranch}
        title="Version Control"
        subtitle="A local Git repository per project — save, then commit snapshots of your work."
        actions={
          git?.is_repo && (
            <Button variant="ghost" icon={RefreshCw} onClick={() => refreshGit()}>
              Refresh
            </Button>
          )
        }
      />

      {!name ? (
        <Card>
          <EmptyState icon={GitBranch} title="Project not saved yet" text="Name and save your project in the top bar to use Git." />
        </Card>
      ) : !git?.is_repo ? (
        <Card>
          <EmptyState
            icon={GitBranch}
            title="Git is not initialized"
            text={`Create a repository for “${label}” to track every change.`}
            action={
              <Button variant="primary" icon={GitBranch} onClick={init} loading={busy}>
                Initialize repository
              </Button>
            }
          />
        </Card>
      ) : (
        <>
          <div className="grid-2">
            <Card
              title="Working tree"
              icon={FileDiff}
              actions={<Pill tone="accent">{git.branch}</Pill>}
            >
              {changes.length + git.untracked.length === 0 ? (
                <p className="muted">Clean — nothing to commit. Save the project to pick up editor changes.</p>
              ) : (
                <ul className="file-list">
                  {changes.map((file) => (
                    <li key={`m-${file}`}>
                      <FileDiff size={14} className="tone-warning" /> {file} <Pill tone="warning">modified</Pill>
                    </li>
                  ))}
                  {git.untracked.map((file) => (
                    <li key={`u-${file}`}>
                      <FilePlus2 size={14} className="tone-success" /> {file} <Pill tone="success">new</Pill>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card title="Commit" icon={GitCommitHorizontal} subtitle="Stages everything in the project folder">
              <div className="stack">
                <input
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && commit()}
                  placeholder="e.g. Add input validation and tests"
                />
                <Button variant="primary" icon={GitCommitHorizontal} onClick={commit} loading={busy} disabled={!message.trim()}>
                  Commit
                </Button>
              </div>
            </Card>
          </div>

          <Card
            title="History"
            subtitle={`${git.commits_count} commit${git.commits_count === 1 ? "" : "s"}`}
            icon={GitCommitHorizontal}
          >
            {commits.length === 0 ? (
              <p className="muted">No commits yet.</p>
            ) : (
              <ol className="timeline">
                {commits.map((c) => (
                  <li key={c.hash}>
                    <span className="timeline-dot" />
                    <div>
                      <strong>{c.message}</strong>
                      <small>
                        <code>{c.hash}</code> · {c.author} · {c.time}
                      </small>
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
