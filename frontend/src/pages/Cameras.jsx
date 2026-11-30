import React, { useEffect, useState } from 'react';
import { API_BASE_URL, riskAPI, visionAPI, errorMessage } from '../api/apiClient';
import '../styles/Cameras.css';

const BACKEND_URL = API_BASE_URL.replace(/\/api\/?$/, '');
const fmt = (iso) => (iso ? new Date(iso).toLocaleString(undefined, {
  day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
}) : 'never');

function NewKey({ agent, onDone }) {
  const [copied, setCopied] = useState(false);
  const yaml = [
    `backend_url: ${BACKEND_URL}`,
    `agent_key: ${agent.key}`,
    `facility_name: ${agent.facility_name || ''}`,
  ].join('\n');
  const copy = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  return (
    <div className="new-key" role="status">
      <h3>Agent “{agent.name}” registered</h3>
      <p className="new-key-warning">Copy this key now. It won't be shown again.</p>
      <div className="new-key-box">
        <code>{agent.key}</code>
        <button type="button" className="btn-secondary" onClick={() => copy(agent.key)}>
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <p className="cameras-muted">Put these lines in the site's <code>agent.yaml</code> (or set the key as <code>RSD_AGENT_KEY</code>):</p>
      <pre className="new-key-yaml">{yaml}</pre>
      <button type="button" className="btn-link" onClick={onDone}>Done</button>
    </div>
  );
}

export default function Cameras({ onNavigate }) {
  const [agents, setAgents] = useState([]);
  const [facilities, setFacilities] = useState([]);
  const [name, setName] = useState('');
  const [facility, setFacility] = useState('');
  const [created, setCreated] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    try {
      const res = await visionAPI.listAgents();
      setAgents(res.data);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  useEffect(() => {
    load();
    riskAPI.listAssessments(0, 100)
      .then((res) => setFacilities([...new Set(res.data.map((a) => a.facility_name).filter(Boolean))]))
      .catch(() => {});
  }, []);

  const register = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await visionAPI.createAgent({ name: name.trim(), facility_name: facility.trim() || null });
      setCreated(res.data);
      setName('');
      setFacility('');
      load();
    } catch (err) {
      setError(errorMessage(err, 'Could not register the agent'));
    } finally {
      setBusy(false);
    }
  };

  const revoke = async (agent) => {
    if (!window.confirm(`Revoke "${agent.name}"? It will stop sending events. Its past events are kept.`)) return;
    try {
      await visionAPI.revokeAgent(agent.id);
      load();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <div className="cameras">
      <header>
        <h2>Camera agents</h2>
        <p className="cameras-muted">
          An agent runs on a laptop or mini PC at the site, watches its cameras and sends events here.
          Link it to a facility so its evidence shows up in that facility's Key findings.
        </p>
      </header>

      {error && <div className="error-message">{error}</div>}

      {created ? (
        <NewKey agent={created} onDone={() => setCreated(null)} />
      ) : (
        <form className="agent-form" onSubmit={register}>
          <label>
            Agent name
            <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={100}
                   placeholder="e.g., Warehouse 7 laptop" />
          </label>
          <label>
            Facility (optional)
            <input value={facility} onChange={(e) => setFacility(e.target.value)} maxLength={200}
                   list="facility-names" placeholder="Same name as in your assessments" />
            <datalist id="facility-names">
              {facilities.map((f) => <option key={f} value={f} />)}
            </datalist>
          </label>
          <button type="submit" className="btn-primary" disabled={busy || !name.trim()}>
            {busy ? 'Registering…' : 'Register agent'}
          </button>
        </form>
      )}

      <section>
        <h3>Your agents</h3>
        {agents.length === 0 ? (
          <p className="cameras-muted">None yet.</p>
        ) : (
          <table className="agents-table">
            <thead>
              <tr><th>Name</th><th>Facility</th><th>Status</th><th>Cameras</th><th>Last seen</th><th aria-label="Actions" /></tr>
            </thead>
            <tbody>
              {agents.map((a) => (
                <tr key={a.id} className={a.revoked ? 'is-revoked' : ''}>
                  <td>{a.name}<div className="cameras-muted"><code>{a.key_prefix}…</code></div></td>
                  <td>{a.facility_name || '—'}</td>
                  <td>
                    <span className="severity-dot" aria-hidden="true"
                          style={{ background: a.revoked ? '#6b7280' : a.online ? '#28a745' : '#dc3545' }} />
                    {a.revoked ? 'Revoked' : a.online ? 'Online' : 'Offline'}
                  </td>
                  <td>{a.camera_count}</td>
                  <td>{fmt(a.last_seen_at)}</td>
                  <td>
                    {!a.revoked && (
                      <button type="button" className="btn-link btn-danger-link" onClick={() => revoke(a)}>Revoke</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {agents.some((a) => !a.revoked) && (
        <button type="button" className="btn-secondary" onClick={() => onNavigate('monitoring')}>Open Live monitoring</button>
      )}
    </div>
  );
}
