import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import type { ReactNode, RefObject } from "react";

import { getFocusableElements, trapFocusTarget } from "./lib/focusTrap";

/**
 * Make a modal dialog keyboard-accessible: focus an element inside it on open,
 * keep Tab/Shift+Tab cycling within it, dismiss on Escape, and return focus to
 * whatever opened the dialog once it closes. Runs once for the dialog's
 * lifetime — the dialog only mounts while open, so mount/unmount is open/close.
 */
function useModalDialog(
  containerRef: RefObject<HTMLElement | null>,
  onDismiss: () => void,
  focusInitial: () => void,
): void {
  useEffect(() => {
    // Whatever had focus when the dialog opened is where focus returns on close.
    const invoker = document.activeElement as HTMLElement | null;
    focusInitial();

    const handleKeyDown = (event: KeyboardEvent): void => {
      if (event.key === "Escape") {
        event.preventDefault();
        onDismiss();
        return;
      }
      if (event.key !== "Tab") {
        return;
      }
      const container = containerRef.current;
      if (container === null) {
        return;
      }
      const focusable = getFocusableElements(container);
      const currentIndex = focusable.indexOf(document.activeElement as HTMLElement);
      const target = trapFocusTarget(currentIndex, focusable.length, event.shiftKey);
      if (target !== null) {
        event.preventDefault();
        focusable[target]?.focus();
      }
    };

    document.addEventListener("keydown", handleKeyDown, true);
    return () => {
      document.removeEventListener("keydown", handleKeyDown, true);
      if (invoker !== null && invoker.isConnected) {
        invoker.focus();
      }
    };
    // focusInitial is redefined each render but only the mount call matters.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [containerRef, onDismiss]);
}

type ConfirmTone = "default" | "danger";

export type ConfirmOptions = {
  title?: string;
  message: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: ConfirmTone;
};

type ConfirmFn = (options: ConfirmOptions) => Promise<boolean>;

const ConfirmDialogContext = createContext<ConfirmFn | null>(null);

type PendingConfirm = ConfirmOptions & { resolve: (value: boolean) => void };

export type PromptOptions = {
  title?: string;
  label?: string;
  placeholder?: string;
  defaultValue?: string;
  confirmLabel?: string;
  cancelLabel?: string;
};

type PromptFn = (options: PromptOptions) => Promise<string | null>;

const PromptDialogContext = createContext<PromptFn | null>(null);

type PendingPrompt = PromptOptions & { resolve: (value: string | null) => void };

export function ConfirmDialogProvider({ children }: { children: ReactNode }): ReactNode {
  const [pending, setPending] = useState<PendingConfirm | null>(null);
  const [pendingPrompt, setPendingPrompt] = useState<PendingPrompt | null>(null);

  const confirm = useCallback<ConfirmFn>(
    (options) =>
      new Promise<boolean>((resolve) => {
        setPending({ ...options, resolve });
      }),
    [],
  );

  const prompt = useCallback<PromptFn>(
    (options) =>
      new Promise<string | null>((resolve) => {
        setPendingPrompt({ ...options, resolve });
      }),
    [],
  );

  const settle = useCallback((result: boolean) => {
    setPending((current) => {
      current?.resolve(result);
      return null;
    });
  }, []);

  const settlePrompt = useCallback((result: string | null) => {
    setPendingPrompt((current) => {
      current?.resolve(result);
      return null;
    });
  }, []);

  return (
    <ConfirmDialogContext.Provider value={confirm}>
      <PromptDialogContext.Provider value={prompt}>
        {children}
        {pending ? (
          <ConfirmDialog
            options={pending}
            onCancel={() => settle(false)}
            onConfirm={() => settle(true)}
          />
        ) : null}
        {pendingPrompt ? (
          <PromptDialog
            options={pendingPrompt}
            onCancel={() => settlePrompt(null)}
            onConfirm={(value) => settlePrompt(value)}
          />
        ) : null}
      </PromptDialogContext.Provider>
    </ConfirmDialogContext.Provider>
  );
}

export function useConfirm(): ConfirmFn {
  const confirm = useContext(ConfirmDialogContext);
  if (confirm === null) {
    throw new Error("useConfirm must be used within a ConfirmDialogProvider");
  }
  return confirm;
}

export function usePrompt(): PromptFn {
  const prompt = useContext(PromptDialogContext);
  if (prompt === null) {
    throw new Error("usePrompt must be used within a ConfirmDialogProvider");
  }
  return prompt;
}

function ConfirmDialog({
  options,
  onCancel,
  onConfirm,
}: {
  options: ConfirmOptions;
  onCancel: () => void;
  onConfirm: () => void;
}): ReactNode {
  const dialogRef = useRef<HTMLDivElement>(null);
  const confirmButtonRef = useRef<HTMLButtonElement>(null);
  const titleId = useId();

  useModalDialog(dialogRef, onCancel, () => confirmButtonRef.current?.focus());

  const tone = options.tone ?? "default";
  const hasTitle = Boolean(options.title);

  return (
    <div className="confirm-overlay" role="presentation" onClick={onCancel}>
      <div
        aria-label={hasTitle ? undefined : "Confirm"}
        aria-labelledby={hasTitle ? titleId : undefined}
        aria-modal="true"
        className="confirm-dialog"
        onClick={(event) => event.stopPropagation()}
        ref={dialogRef}
        role="alertdialog"
      >
        {options.title ? (
          <strong className="confirm-title" id={titleId}>
            {options.title}
          </strong>
        ) : null}
        <div className="confirm-message">{options.message}</div>
        <div className="confirm-actions">
          <button className="ghost-button compact" onClick={onCancel} type="button">
            {options.cancelLabel ?? "Cancel"}
          </button>
          <button
            className={tone === "danger" ? "ghost-button compact danger" : "primary-button compact"}
            onClick={onConfirm}
            ref={confirmButtonRef}
            type="button"
          >
            {options.confirmLabel ?? "Confirm"}
          </button>
        </div>
      </div>
    </div>
  );
}

function PromptDialog({
  options,
  onCancel,
  onConfirm,
}: {
  options: PromptOptions;
  onCancel: () => void;
  onConfirm: (value: string) => void;
}): ReactNode {
  const formRef = useRef<HTMLFormElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState(options.defaultValue ?? "");
  const titleId = useId();
  const hasTitle = Boolean(options.title);

  useModalDialog(formRef, onCancel, () => {
    inputRef.current?.focus();
    inputRef.current?.select();
  });

  return (
    <div className="confirm-overlay" role="presentation" onClick={onCancel}>
      <form
        aria-label={hasTitle ? undefined : "Prompt"}
        aria-labelledby={hasTitle ? titleId : undefined}
        aria-modal="true"
        className="confirm-dialog"
        onClick={(event) => event.stopPropagation()}
        ref={formRef}
        role="dialog"
        onSubmit={(event) => {
          event.preventDefault();
          const trimmed = value.trim();
          if (trimmed !== "") {
            onConfirm(trimmed);
          }
        }}
      >
        {options.title ? (
          <strong className="confirm-title" id={titleId}>
            {options.title}
          </strong>
        ) : null}
        <label className="prompt-field">
          {options.label ?? "Value"}
          <input
            className="prompt-input"
            onChange={(event) => setValue(event.target.value)}
            placeholder={options.placeholder}
            ref={inputRef}
            type="text"
            value={value}
          />
        </label>
        <div className="confirm-actions">
          <button className="ghost-button compact" onClick={onCancel} type="button">
            {options.cancelLabel ?? "Cancel"}
          </button>
          <button className="primary-button compact" disabled={value.trim() === ""} type="submit">
            {options.confirmLabel ?? "Save"}
          </button>
        </div>
      </form>
    </div>
  );
}
