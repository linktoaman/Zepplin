import { useCallback, useEffect, useRef, useState } from 'react';

import apiClient, { ApiError } from './apiClient.js';

export const adminQueuePath = '/admin/requests';

export function adminRequestPath(id) {
  return `${adminQueuePath}/${encodeURIComponent(id)}`;
}

export function usePendingQueue(detailId, onSessionLoss) {
  const [resource, setResource] = useState(null);
  const read = useRef(null);
  const reconciled = useRef(false);

  const refresh = useCallback(() => {
    read.current?.abort();
    const controller = new globalThis.AbortController();
    const { signal } = controller;
    read.current = controller;
    apiClient(adminQueuePath, { signal, onSessionLoss }).then((requests) => {
      if (!Array.isArray(requests)) {
        throw new ApiError(0);
      }
      if (!signal.aborted) {
        setResource({ requests });
      }
    }).catch((error) => {
      if (!signal.aborted) {
        setResource({ error });
      }
    });
  }, [onSessionLoss]);

  useEffect(() => () => read.current?.abort(), []);

  useEffect(() => {
    if (detailId) {
      reconciled.current = false;
    } else if (!reconciled.current) {
      refresh();
    }
  }, [detailId, refresh]);

  function invalidate() {
    read.current?.abort();
    reconciled.current = false;
    setResource(null);
  }

  function retry() {
    setResource(null);
    refresh();
  }

  function reconcile() {
    reconciled.current = true;
    retry();
  }

  return { resource, retry, reconcile, invalidate };
}

export async function recordDecision(id, status, options) {
  const request = await apiClient(`${adminRequestPath(id)}/decision`, {
    ...options, method: 'POST', body: { status },
  });
  if (request?.id !== id || request.status !== status
    || typeof request.employee?.display_name !== 'string'
    || typeof request.leave_type?.label !== 'string'
    || typeof request.start_date !== 'string' || typeof request.end_date !== 'string') {
    throw new ApiError(0);
  }
  return request;
}
