import { useEffect, useState } from 'react';

import apiClient, { ApiError } from './apiClient.js';

const requestPath = (id) => `/requests/${encodeURIComponent(id)}`;

async function submitRequest(body, options) {
  const request = await apiClient('/requests', { ...options, body, method: 'POST' });
  if (!request?.id || request.status !== 'Pending') {
    throw new ApiError(0);
  }
  return request;
}

async function withdrawRequest(id, options) {
  const request = await apiClient(`${requestPath(id)}/withdraw`, { ...options, method: 'POST' });
  if (request?.id !== id || request.status !== 'Withdrawn') {
    throw new ApiError(0);
  }
  return request;
}

function useLeaveResource(path, onSessionLoss) {
  const [version, setVersion] = useState(0);
  const [result, setResult] = useState(null);

  useEffect(() => {
    const controller = new globalThis.AbortController();
    const { signal } = controller;
    apiClient(path, { signal, onSessionLoss }).then((record) => {
      if (!record) {
        throw new ApiError(0);
      }
      if (!signal.aborted) {
        setResult({ path, version, record });
      }
    }).catch((error) => {
      if (!signal.aborted) {
        setResult({ path, version, error });
      }
    });
    return () => controller.abort();
  }, [path, onSessionLoss, version]);

  const current = result?.path === path && result.version === version ? result : null;
  return {
    record: current?.record,
    error: current?.error,
    retry: () => setVersion((previous) => previous + 1),
    update: (record) => setResult({ path, version, record }),
  };
}

const calendarFormatter = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeZone: 'UTC' });

function formatLeaveDates(startDate, endDate) {
  const start = calendarFormatter.format(new Date(`${startDate}T00:00:00Z`));
  if (startDate === endDate) {
    return start;
  }
  const end = calendarFormatter.format(new Date(`${endDate}T00:00:00Z`));
  return `${start} – ${end}`;
}

export { formatLeaveDates, requestPath, submitRequest, useLeaveResource, withdrawRequest };
