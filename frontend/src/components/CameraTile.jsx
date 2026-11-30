import React from 'react';
import useSnapshot from '../utils/useSnapshot';

const STATUS = {
  healthy: { label: 'Healthy', color: '#28a745' },
  covered: { label: 'Covered', color: '#ffc107' },
  blurred: { label: 'Blurred', color: '#ffc107' },
  moved: { label: 'Moved', color: '#ffc107' },
  offline: { label: 'Offline', color: '#dc3545' },
};

export default function CameraTile({ camera, onOpenSnapshot }) {
  const { url } = useSnapshot(camera.last_snapshot_event_id);
  const offline = !camera.agent_online || camera.status === 'offline';
  const status = offline ? STATUS.offline : (STATUS[camera.status] || STATUS.healthy);
  const blocked = camera.health?.blocked_exits || [];
  const counts = Object.entries(camera.counts || {});
  const occupancy = Object.entries(camera.occupancy || {}).filter(([, n]) => n > 0);

  return (
    <article className={`camera-tile ${offline ? 'camera-tile--offline' : ''}`}>
      <header className="camera-tile-head">
        <h3>{camera.name}</h3>
        <span className="camera-status">
          <span className="severity-dot" style={{ background: status.color }} aria-hidden="true" />
          {status.label}
        </span>
      </header>
      {blocked.length > 0 && (
        <p className="camera-alert">▲ Exit blocked: {blocked.join(', ')}</p>
      )}
      {url ? (
        <button type="button" className="camera-snapshot" onClick={() => onOpenSnapshot(camera.last_snapshot_event_id)}>
          <img src={url} alt={`Latest event at ${camera.name}`} />
        </button>
      ) : (
        <div className="camera-snapshot camera-snapshot--empty">No events yet</div>
      )}
      <dl className="camera-facts">
        {counts.map(([line, c]) => (
          <div key={line}><dt>{line}</dt><dd>{c.in} in · {c.out} out</dd></div>
        ))}
        {occupancy.map(([zone, n]) => (
          <div key={zone}><dt>{zone}</dt><dd>{n} {n === 1 ? 'person' : 'people'} now</dd></div>
        ))}
        {!offline && camera.health?.fps != null && (
          <div><dt>Processing</dt><dd>{camera.health.fps} fps</dd></div>
        )}
      </dl>
      <footer className="camera-tile-foot">
        {camera.agent_name}{camera.facility_name ? ` · ${camera.facility_name}` : ''}
        {offline && !camera.agent_online && ' · agent not connected'}
      </footer>
    </article>
  );
}
