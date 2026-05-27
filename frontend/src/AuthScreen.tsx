import {
  ArrowRight,
  BadgeCheck,
  CheckCircle2,
  Database,
  KeyRound,
  LockKeyhole,
  MailCheck,
  MessageSquareText,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { FormEvent, ReactNode, useState } from "react";

import { ApiError, login, register, resendEmailVerification, verifyEmail } from "./lib/api";
import { getPasswordRequirements, isPasswordPolicySatisfied } from "./lib/passwordPolicy";
import type { AuthMode, AuthSession } from "./types";

const authModeLabels: Record<AuthMode, string> = {
  login: "Sign in",
  register: "Create account",
};

type PendingEmailVerification = {
  email: string;
  localCode: string | null;
};

type AuthScreenProps = {
  onAuthenticated: (authSession: AuthSession, shouldRemember: boolean) => void;
};

export function AuthScreen({ onAuthenticated }: AuthScreenProps) {
  const [mode, setMode] = useState<AuthMode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [rememberMe, setRememberMe] = useState(false);
  const [pendingVerification, setPendingVerification] =
    useState<PendingEmailVerification | null>(null);
  const [verificationCode, setVerificationCode] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isResendingCode, setIsResendingCode] = useState(false);
  const passwordRequirements = getPasswordRequirements(password);
  const canSubmit =
    mode === "login" || (password.length > 0 && isPasswordPolicySatisfied(password));

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setErrorMessage(null);
    setIsSubmitting(true);

    try {
      const response =
        mode === "login"
          ? await login(email, password)
          : await register(email, password, fullName.trim() || null);

      if (response.email_verification_required) {
        setPendingVerification({
          email,
          localCode: response.email_verification_code,
        });
        setVerificationCode("");
        return;
      }

      onAuthenticated(
        {
          accessToken: response.access_token,
          refreshToken: response.refresh_token,
          user: response.user,
        },
        mode === "login" && rememberMe,
      );
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Authentication failed. Please try again.",
      );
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
      onAuthenticated(
        {
          accessToken: response.access_token,
          refreshToken: response.refresh_token,
          user: response.user,
        },
        false,
      );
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
  }

  return (
    <main className="auth-page">
      <section className="auth-visual" aria-label="Product overview">
        <div className="auth-visual-top">
          <div className="brand-mark">
            <Database size={24} strokeWidth={2.2} />
          </div>
          <div className="release-pill">
            <Sparkles size={15} />
            Secure workspace console
          </div>
        </div>

        <div className="auth-copy">
          <p className="eyebrow">Provider-agnostic data assistant</p>
          <h1>SQL Assistant</h1>
          <p>
            Connect workspaces, LLM providers, and databases from one secure control surface.
          </p>
        </div>

        <div className="connection-panel" aria-label="Workspace setup summary">
          <div className="connection-panel-header">
            <div>
              <p className="eyebrow">Workspace setup</p>
              <h3>Start with a private environment</h3>
            </div>
            <span>Local</span>
          </div>
          <div className="connection-list">
            <SignalRow icon={<ShieldCheck size={18} />} label="Workspace isolation" value="On" />
            <SignalRow icon={<KeyRound size={18} />} label="Encrypted credentials" value="On" />
            <SignalRow icon={<MessageSquareText size={18} />} label="Session history" value="On" />
          </div>
        </div>
      </section>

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
                <p className="eyebrow">Account access</p>
                <h2>{authModeLabels[mode]}</h2>
              </div>
              <LockKeyhole size={22} />
            </div>

            <div className="segmented-control" aria-label="Authentication mode">
              {(["login", "register"] as const).map((authMode) => (
                <button
                  className={mode === authMode ? "active" : ""}
                  key={authMode}
                  onClick={() => {
                    setMode(authMode);
                    setErrorMessage(null);
                  }}
                  type="button"
                >
                  {authModeLabels[authMode]}
                </button>
              ))}
            </div>

            <form className="auth-form" onSubmit={handleSubmit}>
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

              <label>
                Email
                <input
                  autoComplete="email"
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="you@company.com"
                  required
                  type="email"
                  value={email}
                />
              </label>

              <label>
                Password
                <input
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  minLength={8}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="At least 8 characters"
                  required
                  type="password"
                  value={password}
                />
              </label>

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

              {mode === "login" ? (
                <label className="remember-row">
                  <input
                    checked={rememberMe}
                    onChange={(event) => setRememberMe(event.target.checked)}
                    type="checkbox"
                  />
                  Keep me signed in
                </label>
              ) : null}

              {errorMessage ? <p className="form-error">{errorMessage}</p> : null}

              <button className="primary-button" disabled={isSubmitting || !canSubmit} type="submit">
                {isSubmitting ? "Working..." : authModeLabels[mode]}
                <ArrowRight size={18} />
              </button>
            </form>

            <div className="auth-assurance" aria-label="Security notes">
              <BadgeCheck size={17} />
              <span>Credentials stay encrypted and scoped to your workspace.</span>
            </div>
          </>
        )}
      </section>
    </main>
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
          <p className="eyebrow">Email verification</p>
          <h2>Enter your code</h2>
        </div>
        <MailCheck size={22} />
      </div>

      <div className="verification-summary">
        <p>We sent a 6-digit code to</p>
        <strong>{email}</strong>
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
            onChange={(event) => onVerificationCodeChange(event.target.value)}
            placeholder="123456"
            required
            type="text"
            value={verificationCode}
          />
        </label>

        {errorMessage ? <p className="form-error">{errorMessage}</p> : null}

        <button
          className="primary-button"
          disabled={isSubmitting || verificationCode.length !== 6}
          type="submit"
        >
          {isSubmitting ? "Verifying..." : "Verify email"}
          <ArrowRight size={18} />
        </button>
      </form>

      <div className="verification-actions">
        <button disabled={isResendingCode} onClick={onResend} type="button">
          <RefreshCw size={16} />
          {isResendingCode ? "Sending..." : "Resend code"}
        </button>
        <button onClick={onBack} type="button">
          Use another email
        </button>
      </div>
    </>
  );
}

function SignalRow({ icon, label, value }: { icon: ReactNode; label: string; value: string }) {
  return (
    <div className="signal-row">
      <span>{icon}</span>
      <p>{label}</p>
      <strong>{value}</strong>
    </div>
  );
}
