import { createContext, useContext } from "react";
import type {
  GitStatus,
  Health,
  PendingChange,
  ProjectSummary,
  ToastKind,
  User,
  ViewId,
  Workspace,
} from "../types";

export type WorkbenchApi = {
  ws: Workspace;
  update: (patch: Partial<Workspace>) => void;
  /** Update one file's content. */
  setFile: (path: string, content: string) => void;
  resetWorkspace: () => void;

  view: ViewId;
  goTo: (view: ViewId) => void;

  notify: (message: string, kind?: ToastKind) => void;
  proposeChange: (change: PendingChange) => void;

  health: Health;
  refreshHealth: () => Promise<void>;
  openSettings: () => void;

  user: User | null;
  signOut: () => Promise<void>;

  projects: ProjectSummary[];
  projectBusy: boolean;
  refreshProjects: () => Promise<void>;
  saveProject: () => Promise<void>;
  openProject: (name: string) => Promise<void>;
  deleteProject: (name: string) => Promise<void>;
  newProject: () => void;
  openShare: (name: string) => void;
  /** False when the signed-in user only has view access to the open project. */
  canEdit: boolean;

  git: GitStatus | null;
  refreshGit: (name?: string) => Promise<void>;

  fullAnalysisRunning: boolean;
  runFullAnalysis: () => Promise<void>;

  /** Latest error trace from running code or tests ("" when everything passed). */
  detectedError: string;
};

export const WorkbenchContext = createContext<WorkbenchApi | null>(null);

export function useWorkbench(): WorkbenchApi {
  const value = useContext(WorkbenchContext);
  if (!value) throw new Error("useWorkbench must be used inside <WorkbenchProvider>");
  return value;
}
