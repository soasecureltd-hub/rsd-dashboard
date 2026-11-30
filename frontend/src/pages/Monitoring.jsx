import React, { useCallback, useEffect, useRef, useState } from 'react';
import { visionAPI, errorMessage } from '../api/apiClient';
import CameraTile from '../components/CameraTile';
import EventFeed, { EVENT_TYPE_LABELS } from '../components/EventFeed';
import usePolling from '../utils/usePolling';
import useSnapshot from '../utils/useSnapshot';
import '../styles/Monitoring.css';

const POLL_MS = 5000;
const KEEP = 100;

function SnapshotViewer({ eventId, onClose }) {
  const { url, loading } = useSnapshot(eventId);
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div className="snapshot-viewer" role="dialog" aria-modal="true" aria-label="Event snapshot" onClick={onClose}>
      <div className="snapshot-viewer-inner" onClick={(e) => e.stopPropagation()}>
        {url ? <img src={url} alt="Event snapshot" /> : <p>{loading ? 'Loading…' : 'Snapshot not available.'}</p>}
        <button type="button" className="btn-secondary" onClick={onClose}>Close</button>
      </div>
    </div>
  );
}

export default function Monitoring({ onNavigate }) {
  const [agents, setAgents] = useState(null);
  const [cameras, setCameras] = useState([]);
  const [events, setEvents] = useState([]);
  const [typeFilter, setTypeFilter] = useState('');
  const [cameraFilter, setCameraFilter] = useState('');
  const [error, setError] = useState(null);
  const [olderDone, setOlderDone] = useState(false);
  const [viewing, setViewing] = useState(null);
  const newestId = useRef(null);

  const filters = { type: typeFilter || undefined, cameraId: cameraFilter ? Number(cameraFilter) : undefined };

  // A filter change starts the feed afresh.
  useEffect(() => {
    newestId.current = null;
    setEvents([]);
    setOlderDone(false);
  }, [typeFilter, cameraFilter]);

  const poll = useCallback(async () => {
    try {
      const [agentRes, camRes, evRes] = await Promise.all([
        visionAPI.listAgents(),
        visionAPI.listCameras(),
        visionAPI.listEvents({ ...filters, afterId: newestId.current ?? undefined }),
      ]);
      setAgents(agentRes.data);
      setCameras(camRes.data);
      if (evRes.data.length) {
        newestId.current = evRes.data[0].id;
        setEvents((prev) => {
          const seen = new Set(prev.map((e) => e.id));
          const fresh = evRes.data.filter((e) => !seen.has(e.id));
          return [...fresh, ...prev].slice(0, Math.max(KEEP, prev.length));
        });
      }
      setError(null);
    } catch (err) {
      setError(errorMessage(err, 'Could not reach the server. Retrying…'));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typeFilter, cameraFilter]);

  usePolling(poll, POLL_MS, [poll]);

  const loadOlder = async () => {
    const oldest = events[events.length - 1];
    if (!oldest) return;
    try {
      const res = await visionAPI.listEvents({ ...filters, beforeId: oldest.id });
      if (res.data.length === 0) setOlderDone(true);
      setEvents((prev) => [...prev, ...res.data]);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const ack = async (id) => {
    try {
      const res = await visionAPI.ackEvent(id);
      setEvents((prev) => prev.map((e) => (e.id === id ? res.data : e)));
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  if (agents === null) {
    return <div className="monitoring"><p className="monitoring-muted">{error || 'Loading…'}</p></div>;
  }

  const activeAgents = agents.filter((a) => !a.revoked);
  if (activeAgents.length === 0) {
    return (
      <div className="monitoring monitoring-empty">
        <h2>No camera agent connected yet</h2>
        <p className="monitoring-muted">
          Register the on-site agent, then start it on the site laptop. Its cameras and events appear here.
        </p>
        <button type="button" className="btn-primary" onClick={() => onNavigate('cameras')}>Set up a camera agent</button>
      </div>
    );
  }

  const online = activeAgents.filter((a) => a.online).length;
  const facilities = [...new Set(activeAgents.map((a) => a.facility_name).filter(Boolean))];

  return (
    <div className="monitoring">
      <header className="monitoring-header">
        <div>
          <h2>Live monitoring{facilities.length === 1 ? ` — ${facilities[0]}` : ''}</h2>
          <p className="monitoring-muted">
            {online} of {activeAgents.length} agent{activeAgents.length === 1 ? '' : 's'} online ·{' '}
            {cameras.length} camera{cameras.length === 1 ? '' : 's'} · updates every 5 seconds
          </p>
        </div>
        <button type="button" className="btn-link" onClick={() => onNavigate('cameras')}>Manage agents</button>
      </header>

      {error && <div className="error-message">{error}</div>}

      <section className="camera-grid" aria-label="Cameras">
        {cameras.map((c) => <CameraTile key={c.id} camera={c} onOpenSnapshot={setViewing} />)}
        {cameras.length === 0 && (
          <p className="monitoring-muted">The agent is registered but hasn't reported any cameras yet.</p>
        )}
      </section>

      <section className="event-section" aria-label="Events">
        <div className="event-toolbar">
          <h3>Events</h3>
          <label>
            Type
            <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
              <option value="">All types</option>
              {Object.entries(EVENT_TYPE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </label>
          <label>
            Camera
            <select value={cameraFilter} onChange={(e) => setCameraFilter(e.target.value)}>
              <option value="">All cameras</option>
              {cameras.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </label>
        </div>
        <EventFeed events={events} onOpenSnapshot={setViewing} onAck={ack} />
        {events.length >= 50 && !olderDone && (
          <button type="button" className="btn-secondary load-older" onClick={loadOlder}>Load older</button>
        )}
      </section>

      {viewing != null && <SnapshotViewer eventId={viewing} onClose={() => setViewing(null)} />}
    </div>
  );
}
