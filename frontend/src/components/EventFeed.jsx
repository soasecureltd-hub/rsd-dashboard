import React from 'react';
import useSnapshot from '../utils/useSnapshot';

export const SEVERITY = {
  urgent: { label: 'Urgent', color: '#dc3545' },      // same red as Critical risk
  attention: { label: 'Attention', color: '#ffc107' }, // same amber as Moderate risk
  info: { label: 'Info', color: '#6b7280' },
};

export const EVENT_TYPE_LABELS = {
  intrusion: 'Restricted area',
  loitering: 'Loitering',
  exit_blocked: 'Blocked exit',
  over_capacity: 'Over capacity',
  camera_covered: 'Camera covered',
  camera_blurred: 'Camera blurred',
  camera_moved: 'Camera moved',
  camera_offline: 'Camera offline',
  condition_cleared: 'Back to normal',
};

const CLEARED_WHAT = {
  exit_blocked: 'exit clear again',
  camera_covered: 'camera uncovered',
  camera_blurred: 'camera image sharp again',
  camera_moved: 'camera view restored',
  camera_offline: 'camera back online',
};

/** One plain sentence per event. */
export function eventText(e) {
  const zone = e.zone_name ? `"${e.zone_name}"` : '';
  const d = e.details || {};
  switch (e.type) {
    case 'intrusion':
      return `Person in restricted area ${zone}${d.armed_by_schedule ? ' after hours' : ''}`;
    case 'loitering':
      return `Someone lingered ${Math.round(d.dwell_seconds || 0)} s at ${zone}`;
    case 'exit_blocked':
      return `Exit ${zone} blocked`;
    case 'over_capacity':
      return `${d.people} people in ${zone} (limit ${d.max_people})`;
    case 'camera_covered': return 'Camera covered';
    case 'camera_blurred': return 'Camera blurred';
    case 'camera_moved': return 'Camera moved';
    case 'camera_offline': return 'Camera offline';
    case 'condition_cleared': {
      const what = CLEARED_WHAT[d.cleared_type] || 'condition cleared';
      const mins = d.lasted_seconds ? ` after ${Math.max(1, Math.round(d.lasted_seconds / 60))} min` : '';
      return `Back to normal: ${what}${mins}`;
    }
    default:
      return e.type;
  }
}

const fmtTime = (iso) => {
  const d = new Date(iso);
  const today = new Date().toDateString() === d.toDateString();
  return today
    ? d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' })
    : d.toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
};

export function SeverityBadge({ severity }) {
  const s = SEVERITY[severity] || SEVERITY.info;
  return (
    <span className={`severity-badge severity-badge--${severity}`}>
      <span className="severity-dot" style={{ background: s.color }} aria-hidden="true" />
      {s.label}
    </span>
  );
}

function Thumb({ eventId, onOpen }) {
  const { url } = useSnapshot(eventId);
  if (!url) return <span className="event-thumb event-thumb--empty" aria-hidden="true" />;
  return (
    <button type="button" className="event-thumb" onClick={() => onOpen(eventId)} aria-label="Open snapshot">
      <img src={url} alt="" />
    </button>
  );
}

export default function EventFeed({ events, onOpenSnapshot, onAck }) {
  if (!events.length) {
    return <p className="monitoring-muted">No events yet. They appear here within a few seconds.</p>;
  }
  return (
    <ul className="event-feed">
      {events.map((e) => (
        <li key={e.id} className={`event-row ${e.acknowledged_at ? 'event-row--acked' : ''}`}>
          <time className="event-time" dateTime={e.started_at}>{fmtTime(e.started_at)}</time>
          <SeverityBadge severity={e.severity} />
          <span className="event-text">
            {eventText(e)}
            <span className="event-where"> · {e.camera_name}</span>
          </span>
          {e.has_snapshot ? <Thumb eventId={e.id} onOpen={onOpenSnapshot} /> : <span className="event-thumb event-thumb--empty" />}
          <button
            type="button"
            className="event-ack"
            onClick={() => onAck(e.id)}
            disabled={!!e.acknowledged_at}
            aria-label={e.acknowledged_at ? 'Acknowledged' : 'Acknowledge'}
            title={e.acknowledged_at ? 'Acknowledged' : 'Acknowledge'}
          >
            ✓
          </button>
        </li>
      ))}
    </ul>
  );
}
