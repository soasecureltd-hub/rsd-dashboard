import { useEffect, useState } from 'react';
import { visionAPI } from '../api/apiClient';

/** Object URL for an event's snapshot (fetched with the auth header), or null. */
export default function useSnapshot(eventId) {
  const [state, setState] = useState({ url: null, loading: false });

  useEffect(() => {
    if (eventId == null) {
      setState({ url: null, loading: false });
      return undefined;
    }
    let url = null;
    let cancelled = false;
    setState((s) => ({ ...s, loading: true }));
    visionAPI.getSnapshot(eventId)
      .then((res) => {
        if (cancelled) return;
        url = URL.createObjectURL(res.data);
        setState({ url, loading: false });
      })
      .catch(() => !cancelled && setState({ url: null, loading: false }));
    return () => {
      cancelled = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [eventId]);

  return state;
}
