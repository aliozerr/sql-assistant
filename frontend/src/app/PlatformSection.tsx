import { Eye } from "lucide-react";

import type { PlatformRole } from "../types";
import type { ConfirmFn, WithAuthenticatedSession } from "./deps";
import { PlatformAuditPanel } from "./platform/PlatformAuditPanel";
import { PlatformOverviewPanel } from "./platform/PlatformOverviewPanel";
import { PlatformUsersPanel } from "./platform/PlatformUsersPanel";
import { usePlatformAdmin, type PlatformView } from "./usePlatformAdmin";

const PLATFORM_VIEW_TABS: { id: PlatformView; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "users", label: "Users" },
  { id: "audit", label: "Audit" },
];

/**
 * The platform-admin console section. Lazy-loaded from App so its charts and
 * console code stay out of the main bundle. Renders read-only for auditors:
 * mutation controls are absent (not disabled), mirroring the API's guarantee.
 */
export function PlatformSection({
  withAuthenticatedSession,
  accessToken,
  activeSection,
  platformRole,
  hasPlatformAccess,
  currentUserId,
  confirm,
}: {
  withAuthenticatedSession: WithAuthenticatedSession;
  accessToken: string;
  activeSection: string;
  platformRole: PlatformRole;
  hasPlatformAccess: boolean;
  currentUserId: string;
  confirm: ConfirmFn;
}) {
  const model = usePlatformAdmin({
    withAuthenticatedSession,
    accessToken,
    activeSection,
    platformRole,
    hasPlatformAccess,
    confirm,
  });
  const { platformView, setPlatformView, canMutate } = model;

  return (
    <section className="platform-section" id="platform" aria-label="Platform administration">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Platform</p>
          <h3>Cross-tenant administration</h3>
        </div>
        {!canMutate ? (
          <span className="platform-readonly-pill" title="Auditors have read-only access.">
            <Eye size={14} />
            Read-only
          </span>
        ) : null}
      </div>

      <nav aria-label="Platform views" className="platform-tabs">
        {PLATFORM_VIEW_TABS.map((tab) => (
          <button
            className={platformView === tab.id ? "active" : ""}
            key={tab.id}
            onClick={() => setPlatformView(tab.id)}
            type="button"
          >
            {tab.label}
          </button>
        ))}
      </nav>

      {platformView === "overview" ? (
        <PlatformOverviewPanel
          error={model.overviewError}
          isLoading={model.isLoadingOverview}
          overview={model.overview}
        />
      ) : null}

      {platformView === "users" ? (
        <PlatformUsersPanel currentUserId={currentUserId} model={model} />
      ) : null}

      {platformView === "audit" ? <PlatformAuditPanel model={model} /> : null}
    </section>
  );
}

export default PlatformSection;
