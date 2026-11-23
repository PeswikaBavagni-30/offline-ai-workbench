import { Crown, Eye, Pencil, Trash2, UserPlus, Users, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiFetch, errorText } from "../lib/api";
import { projectPath } from "../lib/project";
import { useWorkbench } from "../lib/workbench";
import type { Role } from "../types";
import { Button, IconButton, Pill } from "./ui";

type Member = { username: string; role: Role };
const ROLE_ICON = { owner: Crown, editor: Pencil, viewer: Eye };
const ROLE_HELP: Record<Role, string> = {
  owner: "Full control: edit, share and delete",
  editor: "Can edit, save and commit",
  viewer: "Can open, run and read — not save",
};

export function ShareDialog({ project, onClose }: { project: string; onClose: () => void }) {
  const { user, notify, refreshProjects } = useWorkbench();
  const [members, setMembers] = useState<Member[]>([]);
  const [username, setUsername] = useState("");
  const [role, setRole] = useState<Role>("editor");
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const name = project.split("/").pop() ?? project;
  const path = `/projects/${projectPath(project)}/members`;
  const isOwner = members.some((m) => m.username === user?.username && m.role === "owner") || !!user?.is_admin;
  const ownerCount = members.filter((m) => m.role === "owner").length;

  const load = useCallback(async () => {
    try {
      setMembers((await apiFetch(path)).members);
    } catch (error) {
      notify(errorText(error), "error");
    }
  }, [path, notify]);

  useEffect(() => {
    const timer = window.setTimeout(load, 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  useEffect(() => {
    if (!username.trim()) return;
    const timer = window.setTimeout(() => {
      apiFetch(`/users?q=${encodeURIComponent(username.trim())}`)
        .then((data) => setSuggestions(data.users))
        .catch(() => setSuggestions([]));
    }, 250);
    return () => window.clearTimeout(timer);
  }, [username]);

  async function share() {
    setBusy(true);
    try {
      const data = await apiFetch(path, { method: "PUT", body: JSON.stringify({ username: username.trim(), role }) });
      setMembers(data.members);
      notify(`Shared “${name}” with ${username.trim()} (${role}).`, "success");
      setUsername("");
      setSuggestions([]);
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setBusy(false);
    }
  }

  async function changeRole(member: string, next: Role) {
    try {
      const data = await apiFetch(path, { method: "PUT", body: JSON.stringify({ username: member, role: next }) });
      setMembers(data.members);
    } catch (error) {
      notify(errorText(error), "error");
    }
  }

  async function remove(member: string) {
    try {
      const data = await apiFetch(`${path}/${encodeURIComponent(member)}`, { method: "DELETE" });
      if (member === user?.username) {
        notify(`You left “${name}”.`, "info");
        await refreshProjects();
        onClose();
        return;
      }
      setMembers(data.members);
    } catch (error) {
      notify(errorText(error), "error");
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" role="dialog" aria-modal onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div className="modal-title">
            <Users size={18} />
            <div>
              <h2>Share “{name}”</h2>
              <p>People you add can open this project from their sidebar</p>
            </div>
          </div>
          <IconButton icon={X} label="Close" onClick={onClose} />
        </div>

        <div className="modal-body stack">
          {isOwner && (
            <div className="share-form">
              <div className="share-user">
                <input
                  id="share-username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="Username"
                  list="share-suggestions"
                  onKeyDown={(e) => e.key === "Enter" && username.trim() && share()}
                />
                <datalist id="share-suggestions">
                  {suggestions.map((name) => (
                    <option key={name} value={name} />
                  ))}
                </datalist>
              </div>
              <select value={role} onChange={(e) => setRole(e.target.value as Role)} aria-label="Role">
                <option value="editor">Editor</option>
                <option value="viewer">Viewer</option>
                <option value="owner">Owner</option>
              </select>
              <Button variant="primary" icon={UserPlus} onClick={share} loading={busy} disabled={!username.trim()} id="share-add-btn">
                Add
              </Button>
            </div>
          )}

          <ul className="member-list">
            {members.map((member) => {
              const Icon = ROLE_ICON[member.role];
              const self = member.username === user?.username;
              return (
                <li key={member.username}>
                  <div className="avatar">{member.username[0]?.toUpperCase()}</div>
                  <div className="member-text">
                    <strong>
                      {member.username} {self && <Pill>you</Pill>}
                    </strong>
                    <small>{ROLE_HELP[member.role]}</small>
                  </div>
                  {isOwner && !self ? (
                    <select
                      value={member.role}
                      onChange={(e) => changeRole(member.username, e.target.value as Role)}
                      aria-label={`Role of ${member.username}`}
                    >
                      <option value="owner">Owner</option>
                      <option value="editor">Editor</option>
                      <option value="viewer">Viewer</option>
                    </select>
                  ) : (
                    <Pill tone={member.role === "owner" ? "accent" : "neutral"} icon={Icon}>
                      {member.role}
                    </Pill>
                  )}
                  {(isOwner || self) && !(member.role === "owner" && ownerCount <= 1) && (
                    <IconButton
                      icon={Trash2}
                      label={self ? "Leave project" : `Remove ${member.username}`}
                      onClick={() => remove(member.username)}
                    />
                  )}
                </li>
              );
            })}
          </ul>
        </div>
        <div className="modal-footer">
          <Button onClick={onClose}>Done</Button>
        </div>
      </div>
    </div>
  );
}
