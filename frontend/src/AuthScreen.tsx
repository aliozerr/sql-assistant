import {
  ArrowRight,
  CaseUpper,
  CheckCircle2,
  Clock,
  Eye,
  EyeOff,
  LogIn,
  MailCheck,
  Moon,
  RefreshCw,
  Sun,
} from "lucide-react";
import { FormEvent, useEffect, useState } from "react";
import type { KeyboardEvent } from "react";

import { FormError } from "./FormError";
import { ApiError, login, register, resendEmailVerification, verifyEmail } from "./lib/api";
import { getPasswordRequirements, isPasswordPolicySatisfied } from "./lib/passwordPolicy";
import type { AuthMode, AuthSession, WorkspaceInvitationPublic } from "./types";

const authModeLabels: Record<AuthMode, string> = {
  login: "Sign in",
  register: "Create account",
};

type PendingEmailVerification = {
  email: string;
  localCode: string | null;
};

type AuthScreenProps = {
  invitation: WorkspaceInvitationPublic | null;
  invitationError: string | null;
  onAuthenticated: (authSession: AuthSession) => void;
  onToggleTheme: () => void;
  sessionExpired?: boolean;
  themeMode: "light" | "dark";
};

type AuthView = "landing" | AuthMode;

export function AuthScreen({
  invitation,
  invitationError,
  onAuthenticated,
  onToggleTheme,
  sessionExpired = false,
  themeMode,
}: AuthScreenProps) {
  const [authView, setAuthView] = useState<AuthView>(() =>
    invitation || sessionExpired ? "login" : "landing",
  );
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [pendingVerification, setPendingVerification] =
    useState<PendingEmailVerification | null>(null);
  const [verificationCode, setVerificationCode] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [emailAlreadyRegistered, setEmailAlreadyRegistered] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isResendingCode, setIsResendingCode] = useState(false);
  const mode: AuthMode = authView === "register" ? "register" : "login";
  const passwordRequirements = getPasswordRequirements(password);
  const canSubmit =
    mode === "login" || (password.length > 0 && isPasswordPolicySatisfied(password));

  useEffect(() => {
    if (invitation === null) {
      return;
    }
    setAuthView("login");
    setEmail((currentEmail) => currentEmail || invitation.email);
  }, [invitation]);

  function showAuthView(nextAuthView: AuthView): void {
    setAuthView(nextAuthView);
    setErrorMessage(null);
    setEmailAlreadyRegistered(false);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setErrorMessage(null);
    setEmailAlreadyRegistered(false);
    setIsSubmitting(true);

    try {
      if (mode === "register") {
        const registration = await register(email, password, fullName.trim() || null);
        // Registration is token-less and always requires email verification
        // before sign-in, so route straight to the verification step.
        setPendingVerification({
          email,
          localCode: registration.email_verification_code,
        });
        setVerificationCode("");
        return;
      }

      const response = await login(email, password);
      if (response.email_verification_required) {
        setPendingVerification({
          email,
          localCode: response.email_verification_code,
        });
        setVerificationCode("");
        return;
      }

      onAuthenticated({
        accessToken: response.access_token,
        user: response.user,
      });
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && mode === "register") {
        // Email already has an account — steer the user to sign-in instead.
        setEmailAlreadyRegistered(true);
      } else {
        setErrorMessage(
          error instanceof ApiError ? error.message : "Authentication failed. Please try again.",
        );
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleVerifyEmail(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (pendingVerification === null) {
      return;
    }

    setErrorMessage(null);
    setIsSubmitting(true);

    try {
      const response = await verifyEmail(pendingVerification.email, verificationCode);
      onAuthenticated({
        accessToken: response.access_token,
        user: response.user,
      });
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Could not verify email. Please try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleResendVerificationCode(): Promise<void> {
    if (pendingVerification === null) {
      return;
    }

    setErrorMessage(null);
    setIsResendingCode(true);

    try {
      const response = await resendEmailVerification(pendingVerification.email);
      setPendingVerification({
        email: pendingVerification.email,
        localCode: response.email_verification_code,
      });
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Could not resend verification code.",
      );
    } finally {
      setIsResendingCode(false);
    }
  }

  function returnToAuthForm(): void {
    setPendingVerification(null);
    setVerificationCode("");
    setErrorMessage(null);
    setAuthView("register");
  }

  const isLandingView = pendingVerification === null && authView === "landing";

  return (
    <main className={`auth-page ${isLandingView ? "auth-page-landing" : "auth-page-session"}`}>
      <button
        aria-label={`Switch to ${themeMode === "dark" ? "light" : "dark"} theme`}
        className="theme-toggle auth-theme-toggle"
        onClick={onToggleTheme}
        title={`Switch to ${themeMode === "dark" ? "light" : "dark"} theme`}
        type="button"
      >
        {themeMode === "dark" ? <Sun size={17} /> : <Moon size={17} />}
      </button>

      {!isLandingView ? (
        <header className="auth-topbar">
          <button
            className="auth-brand"
            onClick={() => showAuthView("landing")}
            type="button"
          >
            <span>S</span>
            <strong>SQL_Assistant</strong>
          </button>
        </header>
      ) : null}

      {isLandingView ? (
        <section className="auth-landing" aria-label="Product overview">
          <div className="auth-landing-copy">
            <div className="auth-status-line">
              <span />
              <p>Read_only · Validated · Traceable</p>
            </div>
            <h1>
              Ask your database
              <br />
              in <strong>plain English.</strong>
            </h1>
            <p>
              A precision instrument for data teams. Generates read-only SQL, validates
              against your schema, executes bounded queries, and keeps a memory of what
              worked.
            </p>
            <div className="auth-landing-actions">
              <button
                className="primary-button"
                onClick={() => showAuthView("login")}
                type="button"
              >
                Open console
              </button>
              <button
                className="ghost-button"
                onClick={() => showAuthView("login")}
                type="button"
              >
                Sign in
              </button>
            </div>
            <div className="auth-stats" aria-label="Product metrics">
              <div>
                <strong>0</strong>
                <span>Hallucinated rows</span>
              </div>
              <div>
                <strong>&lt;12ms</strong>
                <span>Validation latency</span>
              </div>
              <div>
                <strong>100%</strong>
                <span>Audit coverage</span>
              </div>
            </div>
          </div>

          <div className="auth-sql-preview" aria-label="Generated SQL preview">
            <div className="auth-sql-preview-header">
              <span>Generated SQL</span>
              <strong>5 rows · 12ms</strong>
            </div>
            <pre>{`SELECT u.full_name, SUM(t.amount) AS revenue
FROM   users u
JOIN   transactions t ON u.id = t.user_id
WHERE  t.created_at >= CURRENT_DATE - INTERVAL '3 months'
  AND  u.is_internal = false
GROUP  BY u.id
ORDER  BY revenue DESC
LIMIT  5;`}</pre>
            <div className="auth-preview-table">
              <div>
                <span>Customer</span>
                <span>Revenue</span>
              </div>
              {[
                ["Acme Logistics Corp", "$84,200.00"],
                ["Global Retail Partners", "$72,150.40"],
                ["Vertex Innovations", "$61,000.00"],
              ].map(([customer, revenue]) => (
                <div key={customer}>
                  <span>{customer}</span>
                  <strong>{revenue}</strong>
                </div>
              ))}
            </div>
          </div>
        </section>
      ) : (
        <section className="auth-card" aria-label={authModeLabels[mode]}>
          {pendingVerification ? (
            <EmailVerificationForm
              email={pendingVerification.email}
              errorMessage={errorMessage}
              isResendingCode={isResendingCode}
              isSubmitting={isSubmitting}
              localCode={pendingVerification.localCode}
              onBack={returnToAuthForm}
              onResend={handleResendVerificationCode}
              onSubmit={handleVerifyEmail}
              onVerificationCodeChange={setVerificationCode}
              verificationCode={verificationCode}
            />
          ) : (
            <>
              <div className="auth-card-header">
                <div>
                  <p className="eyebrow">
                    Session / {mode === "login" ? "Sign in" : "Register"}
                  </p>
                  <h2>{mode === "login" ? "Welcome back." : "Provision an account."}</h2>
                </div>
              </div>

              {invitation ? (
                <div className="invitation-summary">
                  <strong>{invitation.workspace_name}</strong>
                  <span>
                    Invited as {invitation.role} · expires{" "}
                    {new Date(invitation.expires_at).toLocaleString()}
                  </span>
                </div>
              ) : null}

              {invitationError ? <FormError>{invitationError}</FormError> : null}

              {sessionExpired && mode === "login" && !invitationError ? (
                <div className="auth-session-notice" role="status">
                  <Clock size={16} aria-hidden />
                  <span>
                    <strong>Session expired.</strong> Please sign in again to continue.
                  </span>
                </div>
              ) : null}

              <form className="auth-form" onSubmit={handleSubmit}>
                <label>
                  Email
                  <input
                    autoComplete="email"
                    onChange={(event) => {
                      setEmail(event.target.value);
                      setEmailAlreadyRegistered(false);
                    }}
                    placeholder="you@company.com"
                    required
                    type="email"
                    value={email}
                  />
                </label>

                {mode === "register" ? (
                  <label>
                    Full name
                    <input
                      autoComplete="name"
                      onChange={(event) => setFullName(event.target.value)}
                      placeholder="Ada Lovelace"
                      type="text"
                      value={fullName}
                    />
                  </label>
                ) : null}

                <PasswordInput
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  onPasswordChange={setPassword}
                  password={password}
                />

                {mode === "register" ? (
                  <div className="password-checklist" aria-label="Password requirements">
                    {passwordRequirements.map((requirement) => (
                      <div className={requirement.isMet ? "met" : ""} key={requirement.key}>
                        <CheckCircle2 size={15} />
                        {requirement.label}
                      </div>
                    ))}
                  </div>
                ) : null}

                {emailAlreadyRegistered ? (
                  <div className="auth-session-notice" role="status">
                    <LogIn size={16} aria-hidden />
                    <span>
                      <strong>This email is already registered.</strong>{" "}
                      <button
                        type="button"
                        className="auth-inline-link"
                        onClick={() => showAuthView("login")}
                      >
                        Sign in instead
                      </button>
                    </span>
                  </div>
                ) : null}

                {errorMessage ? <FormError>{errorMessage}</FormError> : null}

                <button
                  className="primary-button"
                  disabled={isSubmitting || !canSubmit}
                  type="submit"
                >
                  {isSubmitting ? "Working..." : `${authModeLabels[mode]} \u2192`}
                  <ArrowRight size={18} />
                </button>
              </form>

              <div className="auth-footer-link">
                {mode === "login" ? "No account? " : "Already registered? "}
                <button
                  onClick={() => showAuthView(mode === "login" ? "register" : "login")}
                  type="button"
                >
                  {mode === "login" ? "Create one" : "Sign in"}
                </button>
              </div>
            </>
          )}
        </section>
      )}

      <footer className="auth-footer">SQL_Assistant · v1.0</footer>
    </main>
  );
}

function PasswordInput({
  autoComplete,
  onPasswordChange,
  password,
}: {
  autoComplete: string;
  onPasswordChange: (password: string) => void;
  password: string;
}) {
  const [isPasswordVisible, setIsPasswordVisible] = useState(false);
  const [isCapsLockEnabled, setIsCapsLockEnabled] = useState(false);

  function updateCapsLockState(event: KeyboardEvent<HTMLInputElement>): void {
    setIsCapsLockEnabled(event.getModifierState("CapsLock"));
  }

  return (
    <label>
      Password
      <span className="auth-password-field">
        <input
          autoComplete={autoComplete}
          minLength={8}
          onBlur={() => setIsCapsLockEnabled(false)}
          onChange={(event) => onPasswordChange(event.target.value)}
          onKeyDown={updateCapsLockState}
          onKeyUp={updateCapsLockState}
          placeholder="At least 8 characters"
          required
          type={isPasswordVisible ? "text" : "password"}
          value={password}
        />
        {isCapsLockEnabled ? (
          <span
            aria-label="Caps Lock is on"
            className="caps-lock-indicator"
            title="Caps Lock is on"
          >
            <CaseUpper size={16} />
          </span>
        ) : null}
        <button
          aria-label={isPasswordVisible ? "Hide password" : "Show password"}
          onClick={() => setIsPasswordVisible((currentValue) => !currentValue)}
          type="button"
        >
          {isPasswordVisible ? <EyeOff size={17} /> : <Eye size={17} />}
        </button>
      </span>
    </label>
  );
}

function EmailVerificationForm({
  email,
  errorMessage,
  isResendingCode,
  isSubmitting,
  localCode,
  onBack,
  onResend,
  onSubmit,
  onVerificationCodeChange,
  verificationCode,
}: {
  email: string;
  errorMessage: string | null;
  isResendingCode: boolean;
  isSubmitting: boolean;
  localCode: string | null;
  onBack: () => void;
  onResend: () => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onVerificationCodeChange: (code: string) => void;
  verificationCode: string;
}) {
  return (
    <>
      <div className="auth-card-header">
        <div>
          <p className="eyebrow">Session / Verify</p>
          <h2>Confirm your email.</h2>
        </div>
        <MailCheck size={22} />
      </div>

      <div className="verification-summary">
        <p>
          We sent a 6-digit code to <strong>{email}</strong>. Enter it below to
          activate your account.
        </p>
        {localCode ? (
          <div className="local-code">
            Local verification code
            <span>{localCode}</span>
          </div>
        ) : null}
      </div>

      <form className="auth-form" onSubmit={onSubmit}>
        <label>
          Verification code
          <input
            autoComplete="one-time-code"
            inputMode="numeric"
            maxLength={6}
            minLength={6}
            onChange={(event) =>
              onVerificationCodeChange(event.target.value.replace(/\D/g, ""))
            }
            placeholder="000000"
            required
            type="text"
            value={verificationCode}
          />
        </label>

        {errorMessage ? <FormError>{errorMessage}</FormError> : null}

        <button
          className="primary-button"
          disabled={isSubmitting || verificationCode.length !== 6}
          type="submit"
        >
          {isSubmitting ? "Verifying..." : "Verify \u2192"}
          <ArrowRight size={18} />
        </button>
      </form>

      <div className="verification-actions">
        <button disabled={isResendingCode} onClick={onResend} type="button">
          <RefreshCw size={16} />
          {isResendingCode ? "Sending..." : "Resend code"}
        </button>
        <button onClick={onBack} type="button">
          Start over
        </button>
      </div>
    </>
  );
}
