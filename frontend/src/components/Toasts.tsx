import { CheckCircle2, Info, XCircle } from "lucide-react";
import type { ToastKind } from "../types";

export type Toast = { id: number; message: string; kind: ToastKind };

const ICONS = { success: CheckCircle2, error: XCircle, info: Info };

export function Toasts({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: number) => void }) {
  return (
    <div className="toasts" aria-live="polite">
      {toasts.map((toast) => {
        const Icon = ICONS[toast.kind];
        return (
          <button key={toast.id} className={`toast toast-${toast.kind}`} onClick={() => onDismiss(toast.id)}>
            <Icon size={16} />
            <span>{toast.message}</span>
          </button>
        );
      })}
    </div>
  );
}
