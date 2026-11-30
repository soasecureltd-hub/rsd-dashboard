import React, { useEffect, useState } from 'react';
import { visionAPI } from '../api/apiClient';
import '../styles/CameraEvidence.css';

const SEVERITY = {
  urgent: { label: 'Urgent', icon: '!' },
  attention: { label: 'Needs attention', icon: '•' },
};

const fmtAnswer = (field, value) =>
  value == null ? '—' : (typeof value === 'number' && field === 'cctv_functionality' ? `${value}%` : String(value));

/** Apply each suggestion to a copy of the assessment's answers. */
export function applySuggestions(inputData, suggestions, facilityName) {
  const next = { ...inputData, facility_name: facilityName || inputData.facility_name || '' };
  suggestions.forEach(({ section, field, suggested }) => {
    next[section] = { ...(next[section] || {}), [field]: suggested };
  });
  return next;
}

/** "From cameras" on Key findings: what the facility's cameras saw this week. */
export default function CameraEvidence({ assessment, onUseSuggestions }) {
  const [evidence, setEvidence] = useState(null);

  useEffect(() => {
    let cancelled = false;
    setEvidence(null);
    visionAPI.getEvidence(assessment.id)
      .then((res) => !cancelled && setEvidence(res.data))
      .catch(() => !cancelled && setEvidence(null));   // no cameras section if it can't load
    return () => { cancelled = true; };
  }, [assessment.id]);

  if (!evidence?.has_cameras) return null;

  const total = Object.values(evidence.counts).reduce((a, b) => a + b, 0);
  const summary = [
    `${evidence.cameras_total} camera${evidence.cameras_total === 1 ? '' : 's'}`,
    evidence.healthy_share != null ? `working ${Math.round(evidence.healthy_share)}% of the time` : null,
    `${total} event${total === 1 ? '' : 's'}`,
  ].filter(Boolean).join(' · ');

  return (
    <section className="kf-section camera-evidence" aria-label="From cameras">
      <h3>From cameras (last {evidence.days} days)</h3>
      <p className="kf-muted">{summary}</p>

      {evidence.findings.length > 0 && (
        <ul className="kf-concerns">
          {evidence.findings.map((f) => (
            <li key={f.headline} className={`kf-concern kf-concern--${f.severity}`}>
              <div className="kf-concern-head">
                <span className={`kf-badge kf-badge--${f.severity}`}>
                  <span aria-hidden="true">{SEVERITY[f.severity].icon}</span> {SEVERITY[f.severity].label}
                </span>
                <span className="kf-category">Cameras</span>
              </div>
              <h4>{f.headline}</h4>
              <p><span className="kf-term">Why it matters:</span> {f.why}</p>
              <p><span className="kf-term">What to do:</span> {f.action}</p>
            </li>
          ))}
        </ul>
      )}

      {evidence.suggestions.length > 0 ? (
        <>
          <h4 className="ce-subhead">Suggested answer changes</h4>
          <div className="ce-table-wrap">
            <table className="ce-table">
              <thead>
                <tr><th>Question</th><th>You answered</th><th>Cameras suggest</th><th>Why</th></tr>
              </thead>
              <tbody>
                {evidence.suggestions.map((s) => (
                  <tr key={s.field}>
                    <td>{s.label}</td>
                    <td>{fmtAnswer(s.field, s.current)}</td>
                    <td><strong>{fmtAnswer(s.field, s.suggested)}</strong></td>
                    <td>{s.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="ce-actions">
            <button
              type="button"
              className="btn-primary"
              onClick={() => onUseSuggestions(
                applySuggestions(assessment.input_data || {}, evidence.suggestions, assessment.facility_name),
              )}
            >
              Start a new assessment with these
            </button>
            <span className="kf-muted">Nothing changes until you submit the new assessment.</span>
          </div>
        </>
      ) : (
        evidence.findings.length === 0 && (
          <p className="kf-all-clear"><span aria-hidden="true">✓</span> The cameras agree with your answers.</p>
        )
      )}
    </section>
  );
}
