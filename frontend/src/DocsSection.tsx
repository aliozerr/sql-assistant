import { ArrowRight, ExternalLink, LifeBuoy, ShieldCheck, Workflow } from "lucide-react";
import type { ReactNode } from "react";

import type { DashboardSectionId } from "./dashboardConfig";

type DocsStep = {
  title: string;
  body: ReactNode;
  target?: DashboardSectionId;
  targetLabel?: string;
};

const PROVIDER_KEYS: Array<{ name: string; url: string; keyHint: string; modelHint: string }> = [
  {
    name: "OpenAI",
    url: "https://platform.openai.com/api-keys",
    keyHint: "API keys (starts with sk-…)",
    modelHint: "gpt-4.1",
  },
  {
    name: "Anthropic",
    url: "https://console.anthropic.com/settings/keys",
    keyHint: "API keys (starts with sk-ant-…)",
    modelHint: "claude-sonnet-4-6",
  },
  {
    name: "Google (Gemini)",
    url: "https://aistudio.google.com/apikey",
    keyHint: "AI Studio → Get API key",
    modelHint: "gemini-2.5-flash",
  },
  {
    name: "Groq",
    url: "https://console.groq.com/keys",
    keyHint: "API keys (starts with gsk_…)",
    modelHint: "llama-3.3-70b-versatile",
  },
];

const POSTGRES_GRANT = `-- PostgreSQL: a read-only login the assistant can use
CREATE ROLE sql_assistant LOGIN PASSWORD 'choose-a-strong-password';
GRANT CONNECT ON DATABASE your_db TO sql_assistant;
GRANT USAGE ON SCHEMA public TO sql_assistant;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO sql_assistant;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT ON TABLES TO sql_assistant;`;

const MYSQL_GRANT = `-- MySQL: a read-only user the assistant can use
CREATE USER 'sql_assistant'@'%' IDENTIFIED BY 'choose-a-strong-password';
GRANT SELECT ON your_db.* TO 'sql_assistant'@'%';
FLUSH PRIVILEGES;`;

const TROUBLESHOOTING: Array<{ problem: string; fix: ReactNode }> = [
  {
    problem: "“Connection failed” when saving a database",
    fix: (
      <>
        Check the host and port are reachable from the server (firewall / security group), the
        database name is exact, and the read-only user actually has <code>SELECT</code>. Use the
        Test button before saving.
      </>
    ),
  },
  {
    problem: "The assistant writes SQL for the wrong tables or columns",
    fix: (
      <>
        Snapshot your schema in the Metadata tab so it has accurate context, and re-run it after any
        schema change. Naming tables/columns clearly in your question also helps.
      </>
    ),
  },
  {
    problem: "The answer says results may be incomplete",
    fix: (
      <>
        Results are capped by a row limit for safety. Narrow the question (add a filter, a date
        range, or “top 10”) so the full answer fits.
      </>
    ),
  },
  {
    problem: "“Invalid API key” or provider errors",
    fix: (
      <>
        Re-paste the key (they are write-only and never shown again), confirm the default model id
        matches one your provider actually offers, and check the account has remaining quota.
      </>
    ),
  },
];

function buildSteps(): DocsStep[] {
  return [
    {
      title: "Create a workspace",
      target: "overview",
      targetLabel: "Open Overview",
      body: (
        <>
          <p>
            A workspace is your isolated tenant — its connections, chats, memory and members are
            kept fully separate from every other workspace. Whoever creates it becomes the{" "}
            <strong>owner</strong>.
          </p>
          <p>
            Create one from the Overview tab and give it a name (e.g. “Acme Analytics”). You'll
            connect a model and a database to it next, and can invite teammates later.
          </p>
        </>
      ),
    },
    {
      title: "Connect an LLM provider",
      target: "connections",
      targetLabel: "Open Connections",
      body: (
        <>
          <p>
            This is the model that turns your questions into SQL and writes the explanations. In{" "}
            <strong>Connections → LLM providers</strong>, choose a provider, paste an API key, and
            set a <strong>default model</strong> — the exact model id your provider lists. The key
            is encrypted at rest and never shown again.
          </p>
          <table className="docs-table">
            <thead>
              <tr>
                <th>Provider</th>
                <th>Where to get the key</th>
                <th>Example model id</th>
              </tr>
            </thead>
            <tbody>
              {PROVIDER_KEYS.map((provider) => (
                <tr key={provider.name}>
                  <td>
                    <a href={provider.url} rel="noreferrer" target="_blank">
                      {provider.name}
                      <ExternalLink size={12} />
                    </a>
                  </td>
                  <td>{provider.keyHint}</td>
                  <td>
                    <code>{provider.modelHint}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="docs-note">
            Running a self-hosted or third-party gateway? Pick{" "}
            <strong>OpenAI-compatible</strong> and supply your own base URL plus key. Model ids
            change over time — copy the current one from your provider's model list.
          </p>
          <p className="docs-note">
            Running a model locally (Ollama, LM Studio, vLLM…)? Pick{" "}
            <strong>Local model</strong> — no API key needed, just the server's base URL (e.g.{" "}
            <code>http://localhost:11434/v1</code>) and the model name. Note that the URL must be
            reachable from the SQL Assistant <em>server</em>, not your browser.
          </p>
        </>
      ),
    },
    {
      title: "Connect a database",
      target: "connections",
      targetLabel: "Open Connections",
      body: (
        <>
          <p>
            Give the assistant <strong>read-only</strong> access to your data. In{" "}
            <strong>Connections → Databases</strong>, pick the engine and fill in:
          </p>
          <ul className="docs-list">
            <li>
              <strong>PostgreSQL / MySQL</strong> — host, port (defaults <code>5432</code> /{" "}
              <code>3306</code>), database name, username and password. Some setups also need a
              schema or SSL.
            </li>
            <li>
              <strong>SQLite</strong> — the path to the database file the server can read.
            </li>
          </ul>
          <p>
            Always use a dedicated, least-privilege <strong>read-only</strong> user. The assistant
            only ever issues read-only queries, but a read-only grant is your safety net.
            Credentials are encrypted at rest, and the <strong>Test</strong> button verifies the
            connection before you save.
          </p>
          <details className="docs-details">
            <summary>Create a read-only database user</summary>
            <pre className="docs-code">{POSTGRES_GRANT}</pre>
            <pre className="docs-code">{MYSQL_GRANT}</pre>
          </details>
        </>
      ),
    },
    {
      title: "Snapshot your schema",
      target: "metadata",
      targetLabel: "Open Metadata",
      body: (
        <p>
          From the Metadata tab, discover and snapshot your tables, columns and routines. This gives
          the assistant accurate, bounded schema context so it writes correct SQL instead of
          guessing names. It's optional but strongly recommended — re-run it whenever your schema
          changes.
        </p>
      ),
    },
    {
      title: "Ask a question",
      target: "chat",
      targetLabel: "Open Chat",
      body: (
        <>
          <p>
            In the Chat tab, pick your model and database, then ask in plain language. Behind the
            scenes the assistant generates SQL, validates that it's read-only, runs it within safe
            row and time limits, explains the answer, and can chart the result. Expand{" "}
            <strong>SQL trace</strong> on any answer to see the exact SQL it ran, and rate answers
            with 👍 / 👎.
          </p>
          <p className="docs-subhead">Tips for better answers</p>
          <ul className="docs-list">
            <li>Name the entities you mean (“revenue per product category in 2017”).</li>
            <li>Ask one thing at a time; follow-ups keep the conversation's context.</li>
            <li>Add a filter, date range or “top N” when you only need a slice.</li>
            <li>If a number looks off, open the SQL trace to see exactly what ran.</li>
          </ul>
        </>
      ),
    },
    {
      title: "Reuse good answers (Memory)",
      target: "memory",
      targetLabel: "Open Memory",
      body: (
        <p>
          When the assistant nails a question, approve the question → SQL pair in the Memory tab.
          Approved examples (matched to the same schema) are retrieved as context for similar future
          questions, so the assistant gets steadily more accurate on the queries your team actually
          asks. You can reject or remove candidates too.
        </p>
      ),
    },
    {
      title: "Invite your team",
      target: "workspace",
      targetLabel: "Open Workspace",
      body: (
        <>
          <p>From the Workspace tab, invite members by email and assign a role:</p>
          <ul className="docs-list">
            <li>
              <strong>Owner</strong> — full control, including deleting the workspace.
            </li>
            <li>
              <strong>Admin</strong> — manage connections, members and review metrics/audit logs.
            </li>
            <li>
              <strong>Member</strong> — ask questions and use chat.
            </li>
          </ul>
        </>
      ),
    },
    {
      title: "Monitor usage and activity",
      target: "metrics",
      targetLabel: "Open Metrics",
      body: (
        <p>
          The Metrics tab shows usage, latency and token consumption per model and operation — handy
          for spotting slow or expensive models. The Audit logs tab records workspace activity
          (connections, chats, memory) alongside your own sign-in events.
        </p>
      ),
    },
  ];
}

export function DocsSection({
  onNavigate,
}: {
  onNavigate: (section: DashboardSectionId) => void;
}): ReactNode {
  const steps = buildSteps();

  return (
    <section className="docs-section" id="docs" aria-label="Documentation">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Docs</p>
          <h3>Getting started</h3>
        </div>
        <span>{steps.length} steps</span>
      </div>

      <p className="docs-intro">
        SQL Assistant lets you ask questions about your own database in plain language and get
        answers backed by read-only SQL. New here? Work through these steps top to bottom — the
        whole setup takes a few minutes.
      </p>

      <ol className="docs-steps">
        {steps.map((step, index) => (
          <li className="docs-step" key={step.title}>
            <span className="docs-step-number" aria-hidden>
              {index + 1}
            </span>
            <div className="docs-step-body">
              <strong>{step.title}</strong>
              {step.body}
              {step.target ? (
                <button
                  className="docs-step-link"
                  onClick={() => onNavigate(step.target as DashboardSectionId)}
                  type="button"
                >
                  {step.targetLabel}
                  <ArrowRight size={14} />
                </button>
              ) : null}
            </div>
          </li>
        ))}
      </ol>

      <section className="docs-panel" aria-label="How it works">
        <div className="docs-panel-heading">
          <Workflow size={17} />
          <strong>How it works</strong>
        </div>
        <p className="docs-panel-intro">
          When you ask a question, it runs through a short, read-only pipeline:
        </p>
        <ol className="docs-flow">
          <li>
            <strong>Context</strong> — gathers your schema snapshot and any approved memory examples
            relevant to the question.
          </li>
          <li>
            <strong>SQL generation</strong> — the connected model writes a single query for your
            question in your database's dialect.
          </li>
          <li>
            <strong>Validation</strong> — the SQL is parsed and must be strictly read-only; writes,
            DDL or side-effecting calls are rejected before anything runs.
          </li>
          <li>
            <strong>Execution</strong> — the query runs through the read-only connection, capped by
            row and time limits.
          </li>
          <li>
            <strong>Answer</strong> — the result is turned into a concise explanation, and a planner
            may suggest a chart for it.
          </li>
          <li>
            <strong>Memory</strong> — strong question → SQL pairs become candidates you can approve
            to reuse on similar questions later.
          </li>
        </ol>
      </section>

      <section className="docs-panel" aria-label="Troubleshooting">
        <div className="docs-panel-heading">
          <LifeBuoy size={17} />
          <strong>Troubleshooting</strong>
        </div>
        <dl className="docs-faq">
          {TROUBLESHOOTING.map((item) => (
            <div key={item.problem}>
              <dt>{item.problem}</dt>
              <dd>{item.fix}</dd>
            </div>
          ))}
        </dl>
      </section>

      <div className="docs-callout">
        <ShieldCheck size={18} />
        <div>
          <strong>Safe by design</strong>
          <p>
            The assistant only issues read-only SQL — no inserts, updates or schema changes — and
            every query runs within row and time limits. Provider API keys and database credentials
            are encrypted at rest and never returned to the browser.
          </p>
        </div>
      </div>
    </section>
  );
}
