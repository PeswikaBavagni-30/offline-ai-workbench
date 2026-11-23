import { KeyRound, RefreshCw, Server, Settings, X } from "lucide-react";
import { useState } from "react";
import { API_URL, getApiKey, setApiKey } from "../lib/api";
import { useWorkbench } from "../lib/workbench";
import { Button, IconButton, Pill } from "./ui";

export function SettingsModal({ onClose }: { onClose: () => void }) {
  const { health, refreshHealth, refreshProjects, notify } = useWorkbench();
  const [key, setKey] = useState(getApiKey());

  function save() {
    setApiKey(key);
    notify(key.trim() ? "Access key saved in this browser." : "Access key cleared.", "success");
    refreshHealth();
    refreshProjects();
    onClose();
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" role="dialog" aria-modal onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div className="modal-title">
            <Settings size={18} />
            <div>
              <h2>Settings</h2>
              <p>Backend connection and local AI status</p>
            </div>
          </div>
          <IconButton icon={X} label="Close" onClick={onClose} />
        </div>

        <div className="modal-body stack">
          <div className="field">
            <label>
              <Server size={14} /> Backend URL
            </label>
            <code className="code-chip">{API_URL}</code>
            <small>Set with VITE_API_URL when building the frontend.</small>
          </div>

          <div className="field">
            <label htmlFor="api-key-input">
              <KeyRound size={14} /> Access key {health.authRequired && <Pill tone="warning">required</Pill>}
            </label>
            <input
              id="api-key-input"
              type="password"
              autoComplete="off"
              placeholder="Paste the server's API_KEY"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && save()}
            />
            <small>Only needed when the server sets API_KEY. Stored in this browser only.</small>
          </div>

          <div className="field">
            <label>Local AI status</label>
            <div className="health-box">
              <div className="health-row">
                <span>Ollama</span>
                <Pill tone={health.state === "ready" ? "success" : health.state === "checking" ? "neutral" : "warning"}>
                  {health.state}
                </Pill>
              </div>
              {health.detail && <p className="muted small">{health.detail}</p>}
              <div className="model-list">
                {health.models.map((model) => (
                  <Pill key={model} tone="accent">
                    {model}
                  </Pill>
                ))}
                {health.missing.map((model) => (
                  <Pill key={model} tone="danger">
                    missing: {model}
                  </Pill>
                ))}
              </div>
              <div className="health-row">
                <span>Code execution</span>
                <Pill tone={health.codeExecution ? "success" : "neutral"}>
                  {health.codeExecution ? "enabled" : "disabled"}
                </Pill>
              </div>
              <div className="health-row">
                <span>Sandbox</span>
                <Pill tone={!health.sandboxReachable ? "danger" : health.sandboxMode === "container" ? "success" : "warning"}>
                  {health.sandboxMode === "container"
                    ? `container${health.sandboxRuntime ? ` (${health.sandboxRuntime === "gvisor" ? "gVisor" : health.sandboxRuntime})` : ""}${health.sandboxReachable ? "" : " — unreachable"}`
                    : "local process"}
                </Pill>
              </div>
              <div className="health-row">
                <span>Languages</span>
                <div className="model-list">
                  {Object.entries(health.languages).map(([id, support]) => (
                    <Pill key={id} tone={support?.test ? "success" : support?.run ? "warning" : "danger"}>
                      {support?.label ?? id}
                      {support?.test ? "" : support?.run ? " (no tests)" : " (missing)"}
                    </Pill>
                  ))}
                </div>
              </div>
              <div className="health-row">
                <span>Accounts</span>
                <Pill tone={health.authMode === "accounts" ? "success" : "neutral"}>
                  {health.authMode === "accounts" ? "sign-in required" : "single-user mode"}
                </Pill>
              </div>
            </div>
          </div>
        </div>

        <div className="modal-footer">
          <Button variant="ghost" icon={RefreshCw} onClick={refreshHealth}>
            Re-check
          </Button>
          <Button variant="primary" onClick={save} id="save-api-key-btn">
            Save
          </Button>
        </div>
      </div>
    </div>
  );
}
